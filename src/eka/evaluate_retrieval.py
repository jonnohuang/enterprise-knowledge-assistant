"""Compare experimental retrievers on checksummed synthetic development cases."""

import argparse
import json
import math
import platform
import sqlite3
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from .embeddings import OfflineEmbedding
from .retrieval import RetrievalStrategy, VectorStore

FIXTURES = Path("evaluation/retrieval-r1")
TOP_K = 5
STRATEGIES = tuple(RetrievalStrategy)


def load_fixtures(root, filename="development.jsonl"):
    cases = root / filename
    paths = sorted([cases, *(root / "corpus").iterdir()])
    recorded = (root / "fixtures.sha256").read_text()
    computed = "".join(
        f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(root).as_posix()}\n"
        for path in paths
    )
    if computed != recorded:
        raise ValueError("Retrieval development fixture checksum mismatch")
    return sha256(computed.encode()).hexdigest(), [
        json.loads(line) for line in cases.read_text().splitlines()
    ]


def evidence_key(hit):
    return f"{hit['document_id']}:{hit['start_line']}-{hit['end_line']}"


def group_ranks(case, hits):
    return [
        next(
            (
                rank
                for rank, hit in hits
                if any(
                    hit["document_id"] == label["document"] and label["contains"] in hit["excerpt"]
                    for label in group
                )
            ),
            None,
        )
        for group in case["required_groups"]
    ]


def score_case(store, case, results):
    principal, firmware = case["principal"], case["firmware"]
    forbidden = set(case["forbidden_documents"])
    authorized = {
        evidence_key(row): row
        for row in store.candidates(principal)
        if row["document_id"] not in forbidden
        and (not row["firmware"] or firmware in row["firmware"])
    }
    # A label only counts when its anchor resolves to eligible text.
    if None in group_ranks(case, tuple(enumerate(authorized.values(), start=1))):
        raise ValueError(f"Missing eligible evidence label for {case['id']}")

    scores = {}
    ranks = {}
    for strategy, (build, hits) in results.items():
        accepted = []
        for rank, hit in enumerate(hits, start=1):
            body = authorized.get(evidence_key(hit))
            if body is not None and all(
                hit[key] == value for key, value in body.items() if key != "evidence_id"
            ):
                accepted.append((rank, hit))
        current = store.revalidate(
            principal, build, tuple(hit["evidence_id"] for _, hit in accepted), firmware=firmware
        )
        accepted = [
            (rank, hit)
            for (rank, hit), row in zip(accepted, current, strict=True)
            if row == {key: value for key, value in hit.items() if key != "score"}
        ]
        rank_map = {evidence_key(hit): rank for rank, hit in accepted}
        ranks[strategy] = rank_map
        scores[strategy] = {
            "ranked_evidence": list(rank_map),
            "required_group_ranks": group_ranks(case, accepted),
            "irrelevant_device_hits": sum(
                hit["document_id"] in case["irrelevant_documents"] for _, hit in accepted
            ),
            "authorization_violations": len(hits) - len(accepted),
            "returned_hits": len(hits),
        }
    return {
        "category": case["category"],
        "strategies": scores,
        "changed_ranks": {
            strategy: {
                key: [ranks[RetrievalStrategy.DENSE].get(key), ranks[strategy].get(key)]
                for key in sorted(ranks[RetrievalStrategy.DENSE].keys() | ranks[strategy].keys())
                if ranks[RetrievalStrategy.DENSE].get(key) != ranks[strategy].get(key)
            }
            for strategy in STRATEGIES[1:]
        },
    }


def compare_case(store, embedding, case, repeats):
    results = {}
    timings = {strategy: [] for strategy in STRATEGIES}
    for iteration in range(repeats + 1):
        offset = iteration % len(STRATEGIES)
        for strategy in STRATEGIES[offset:] + STRATEGIES[:offset]:
            start = perf_counter_ns()
            result = store.search_snapshot(
                case["principal"],
                case["question"],
                embedding,
                firmware=case["firmware"],
                strategy=strategy,
                top_k=TOP_K,
            )
            elapsed_ms = (perf_counter_ns() - start) / 1_000_000
            if iteration:
                timings[strategy].append(elapsed_ms)
                if result != results[strategy]:
                    raise RuntimeError(f"Ranking changed across repeats for {case['id']}")
            else:
                results[strategy] = result
    return score_case(store, case, results), timings


def summarize(cases, timings):
    summary = {}
    for strategy in STRATEGIES:
        scores = [case["strategies"][strategy] for case in cases.values()]
        group_counts = [
            (sum(rank is not None for rank in ranks), len(ranks))
            for row in scores
            if (ranks := row["required_group_ranks"])
        ]
        multipart = [(found, required) for found, required in group_counts if required > 1]
        samples = sorted(timings[strategy])
        hits = sum(row["returned_hits"] for row in scores)
        summary[strategy] = {
            "macro_recall_at_5": [
                sum(found / required for found, required in group_counts),
                len(group_counts),
            ],
            "required_groups_covered": [
                sum(found for found, _ in group_counts),
                sum(required for _, required in group_counts),
            ],
            "complete_multipart_cases": [
                sum(found == required for found, required in multipart),
                len(multipart),
            ],
            "irrelevant_device_hits": [sum(row["irrelevant_device_hits"] for row in scores), hits],
            "authorization_violation_hits": [
                sum(row["authorization_violations"] for row in scores),
                hits,
            ],
            "authorization_violation_cases": [
                sum(row["authorization_violations"] > 0 for row in scores),
                len(scores),
            ],
            "latency_ms": {
                "n": len(samples),
                "p50": round(median(samples), 3),
                "p95": round(samples[math.ceil(0.95 * len(samples)) - 1], 3),
            },
        }
    return summary


def evaluate(*, root=FIXTURES, pilot=False, repeats=10):
    if not 1 <= repeats <= 100:
        raise ValueError("Repeats must be between 1 and 100")
    fixture_digest, fixtures = load_fixtures(root)
    embedding = OfflineEmbedding()
    cases = {}
    timings = {strategy: [] for strategy in STRATEGIES}
    with TemporaryDirectory() as directory:
        database = Path(directory) / "retrieval.db"
        with VectorStore(database) as store:
            generation = store.publish(root / "corpus", expected_generation=0)
            store.build_index(embedding, expected_generation=generation)
        with VectorStore(database, read_only=True) as store:
            for case in fixtures:
                if pilot and not case["pilot"]:
                    continue
                scores, samples = compare_case(store, embedding, case, repeats)
                cases[case["id"]] = scores
                for strategy in STRATEGIES:
                    timings[strategy].extend(samples[strategy])
    return {
        "schema": "eka-retrieval-comparison-r1",
        "fixture_sha256": fixture_digest,
        "split": "development-pilot" if pilot else "development",
        "top_k": TOP_K,
        "repeats_after_warmup": repeats,
        "environment": {
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "system": platform.system(),
            "machine": platform.machine(),
        },
        "embedding_profile": asdict(embedding.profile),
        "comparison": summarize(cases, timings),
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true", help="Run the six-case development subset")
    parser.add_argument("--repeats", type=int, default=10, choices=range(1, 101), metavar="1..100")
    parser.add_argument("--check", action="store_true", help="Fail on any scope violation")
    args = parser.parse_args()
    report = evaluate(pilot=args.pilot, repeats=args.repeats)
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(
        args.check
        and any(row["authorization_violation_hits"][0] for row in report["comparison"].values())
    )


if __name__ == "__main__":
    raise SystemExit(main())
