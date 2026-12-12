"""Measure a reviewed seed and a separately labelled synthetic scale fixture."""

import argparse
import json
from collections import Counter
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from .embeddings import OfflineEmbedding
from .ingest import canonical_json, is_slug, unique_keys
from .portfolio_demo import PORTFOLIO_TOP_K
from .portfolio_scale import BOUNDARY, ROLE, STRATEGY, ScaleRelease, _normalize, _sha, build_release
from .query import QueryService
from .retrieval import RetrievalStrategy, VectorStore
from .safety import screen

ROOT = Path(__file__).resolve().parents[2]
SEED_CASES = ROOT / "evaluation/portfolio-scale/seed-questions.json"


def _fixture_record(number, family, source, *, restricted=False):
    product, task = (
        ("Larch DNS", "DNS resolver") if family == "dns" else ("Alder Atlas", "search index")
    )
    ref = f"{family}-{number:04d}"
    title = f"{product} checkpoint {ref}"
    body = f"# {title}\n\nFor the {task} checkpoint {ref}, record result stamp 73 in the verification report.\n"
    body += f"\n## {product} version check\n\nThe {task} checkpoint {ref} applies to version 4.5.{number + 1}.\n"
    path = source / f"{ref}.md"
    path.write_text(body, encoding="utf-8")
    return {
        "dataset": "synthetic",
        "revision": "scale-fixture-v1",
        "source_id": ref,
        "source_hashes": [_sha(_normalize(body))],
        "source_url": f"https://example.invalid/fixtures/{ref}",
        "document_id": ref,
        "path": path.name,
        "sha256": _sha(_normalize(body)),
        "title": title,
        "product": product,
        "topics": [task, "Version verification"],
        "versions": [f"4.5.{number + 1}"],
        "rights": "Original synthetic engineering fixture",
        "privacy": "reviewed-public-facts",
        "representation": "original-fact-summary",
        "visibility": "restricted-fixture" if restricted else "public",
        "provider_review": None,
    }


def build_scale_fixture(work):
    source = work / "fixture-sources"
    source.mkdir()
    records = [
        _fixture_record(i, family, source) for family in ("dns", "atlas") for i in range(250)
    ]
    records.append(_fixture_record(901, "atlas", source, restricted=True))
    review = work / "fixture-review.json"
    review.write_text(
        canonical_json(
            {
                "version": 1,
                "review": "Unrelated synthetic scale test, approved only for local engineering",
                "records": records,
            }
        ),
        encoding="utf-8",
    )
    root = work / "fixture-release"
    build_release(review, source, root)
    return ScaleRelease(root)


def _synthetic_questions():
    cases = []
    for family, task in (("dns", "Larch DNS resolver"), ("atlas", "Alder Atlas search index")):
        for i in (7, 35, 69, 106, 147, 212, 249):
            ref = f"{family}-{i:04d}"
            cases.append(
                {
                    "id": f"{family}-fixture-{i}",
                    "question": f"What result stamp does the {task} checkpoint {ref} require?",
                    "expected": [ref],
                }
            )
    cases.append(
        {
            "id": "simulated-private",
            "question": "What result stamp does the Alder Atlas search index checkpoint atlas-0901 require?",
            "expected": [],
        }
    )
    return cases


def _ms(values):
    return round(median(values) / 1_000_000, 3), round(
        sorted(values)[ceil(0.95 * len(values)) - 1] / 1_000_000, 3
    )


def load_cases(path, release):
    cases = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    if type(cases) is not list or not cases:
        raise ValueError("A nonempty set of independent evaluation cases is required")
    guides = {
        item["question"].strip().casefold()
        for scenario in release.scenarios
        for item in scenario["questions"]
    }
    identities, questions = set(), set()
    for case in cases:
        if type(case) is not dict or case.keys() != {"id", "question", "expected"}:
            raise ValueError("Invalid evaluation case fields")
        identity, question, expected = case["id"], case["question"], case["expected"]
        if (
            not is_slug(identity)
            or identity in identities
            or type(question) is not str
            or not 1 <= len(question.strip()) <= BOUNDARY["question_chars"]
            or screen(question)
            or question.strip().casefold() in (questions | guides)
            or type(expected) is not list
            or any(not is_slug(key) or key not in release.by_id for key in expected)
            or len(set(expected)) != len(expected)
        ):
            raise ValueError("Invalid or duplicate independent evaluation case")
        identities.add(identity)
        questions.add(question.strip().casefold())
    return cases


def evaluate(release, cases):
    from .generation import OfflineGeneration

    profile = OfflineEmbedding()
    recalls = Counter()
    reciprocal = Counter()
    results = []
    timings = []
    ranks = (RetrievalStrategy.DENSE, RetrievalStrategy.SPARSE, RetrievalStrategy.RRF)
    supported = sum(bool(case["expected"]) for case in cases)
    with VectorStore(release.root / "index.db", read_only=True) as store:
        release.verify_index(store, profile)
        service = QueryService(
            store, profile, OfflineGeneration(), top_k=PORTFOLIO_TOP_K, strategy=STRATEGY
        )
        for case in cases:
            expected = set(case["expected"])
            if expected:
                _, compared, _ = store.comparison_snapshot(ROLE, case["question"], profile)
                for strategy in ranks:
                    top = tuple(
                        dict.fromkeys(result["document_id"] for result in compared[strategy])
                    )[:5]
                    recalls[strategy] += len(set(top) & expected) / len(expected)
                    reciprocal[strategy] += next(
                        (1 / rank for rank, identity in enumerate(top, 1) if identity in expected),
                        0,
                    )
            start = perf_counter_ns()
            result = service.query(
                ROLE,
                case["question"],
                grounded_generation=release.generate,
                order_context=release.order_context,
            )
            timings.append(perf_counter_ns() - start)
            actual = {item.document_id for item in result.evidence}
            integrity = all(
                (row := store.indexed_evidence(ROLE, item.evidence_id)) is not None
                and row["excerpt"] == item.excerpt
                and row["version_id"] == item.version_id
                for item in result.evidence
            )
            results.append(
                {
                    "id": case["id"],
                    "expected": sorted(expected),
                    "actual": sorted(actual),
                    "expected_status": "answered" if expected else "abstained",
                    "actual_status": result.status,
                    "citation_integrity": integrity,
                }
            )
    return {
        "documents": len(release.records),
        "chunks": len(release.inputs),
        "answerable": supported,
        "matched_answers": sum(
            row["expected"] == row["actual"]
            and row["expected_status"] == row["actual_status"]
            and row["citation_integrity"]
            for row in results
        ),
        "recall_at_5": {
            key: round(recalls[key] / supported, 3) if supported else None for key in ranks
        },
        "mrr_at_5": {
            key: round(reciprocal[key] / supported, 3) if supported else None for key in ranks
        },
        "service_latency_median_p95_ms": _ms(timings),
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument(
        "--cases", type=Path, help="Use a separately reviewed holdout question file"
    )
    parser.add_argument("--synthetic-scale", action="store_true")
    args = parser.parse_args()
    try:
        release = ScaleRelease(args.release)
        report = {
            "reviewed_holdout" if args.cases else "reviewed_seed": evaluate(
                release, load_cases(args.cases or SEED_CASES, release)
            )
        }
    except KeyError, OSError, TypeError, ValueError:
        parser.error("Unable to evaluate the reviewed release and case file")
    if args.synthetic_scale:
        with TemporaryDirectory(prefix="eka-scale-evaluation-") as workspace:
            fixture = build_scale_fixture(Path(workspace))
            report["synthetic_scale"] = evaluate(fixture, _synthetic_questions())
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
