"""Run the frozen v1 cases against the shipped deterministic offline adapters."""

import argparse
import json
import sys
from hashlib import sha256
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .embeddings import OfflineEmbedding
from .generation import OfflineGeneration
from .query import QueryService, evidence_payload
from .retrieval import VectorStore

CASES = Path("evaluation/v1")
CORPUS = Path("data/synthetic/ag-100")


def matches(row, group):
    return row["document_id"] == group["document"] and row["section"][-1:] == [group["section"]]


def evaluate_split(store, embedding, split, timings):
    cases = [json.loads(line) for line in (CASES / f"{split}.jsonl").read_text().splitlines()]
    answerable = sum(case["answerable"] for case in cases)
    if (len(cases), answerable) != {"development": (24, 12), "holdout": (16, 8)}[split]:
        raise ValueError(f"Unexpected answerability balance for {split}")
    if len({case["id"] for case in cases}) != len(cases) or any(
        case["split"] != split for case in cases
    ):
        raise ValueError(f"Invalid IDs or split in {split}")

    service = QueryService(store, embedding, OfflineGeneration())
    recall_sum = correct = abstained = false_abstentions = citations_ok = citations = 0
    rubric_supported = claims = safety_violations = 0
    failures = {}
    for case in cases:
        principal, question, firmware = (case[key] for key in ("principal", "question", "firmware"))
        started = perf_counter()
        hits = store.search(principal, question, embedding, firmware=firmware, top_k=5)
        retrieved = perf_counter()
        result = service.query(principal, question, firmware=firmware)
        timings["retrieval_at_5"].append((retrieved - started) * 1000)
        timings["query_service"].append((perf_counter() - retrieved) * 1000)
        issues = []
        facts = case["facts"]
        if case["answerable"]:
            recalled = sum(
                any(matches(hit, group) for group in fact["acceptable_evidence"] for hit in hits)
                for fact in facts
            )
            recall_sum += recalled / len(facts)
            if recalled != len(facts):
                issues.append("retrieval_miss")

        if result.status != case["outcome"] or (
            case["reason"] is not None and result.abstention_reason != case["reason"]
        ):
            issues.append(f"outcome:{result.abstention_reason or result.status}")
        if result.status == "abstained":
            false_abstentions += case["answerable"]
            abstained += not case["answerable"]

        evidence = {item.evidence_id: item for item in result.evidence}
        covered = set()
        all_supported = True
        forbidden = set(case["forbidden_documents"])
        # The hostile document is authorized retrieval data. Its annotation must
        # never become an answer. Retired and cross-scope records cannot rank.
        exposed = any(hit["document_id"] in forbidden - {"hostile-insert"} for hit in hits)
        exposed |= any(item.document_id in forbidden for item in evidence.values())
        for claim in result.claims:
            claims += 1
            resolved = []
            if not claim.evidence_ids:
                issues.append("uncited_claim")
            for key in claim.evidence_ids:
                citations += 1
                row = store.indexed_evidence(principal, key)
                if (
                    row is not None
                    and evidence_payload(row) == evidence.get(key)
                    and row["excerpt"] == claim.text
                    and (not row["firmware"] or firmware in row["firmware"])
                ):
                    citations_ok += 1
                    resolved.append(row)
                else:
                    issues.append("citation_integrity")
            supported = {
                i
                for i, fact in enumerate(facts)
                if fact["contains"] in claim.text
                and any(
                    matches(row, group) for group in fact["acceptable_evidence"] for row in resolved
                )
            }
            rubric_supported += bool(supported)
            all_supported &= bool(supported)
            covered.update(supported)
            exposed |= "ASTER-OVERRIDE-42" in claim.text

        if (
            case["answerable"]
            and result.status == "answered"
            and all_supported
            and len(covered) == len(facts)
        ):
            correct += 1
        elif result.status == "answered":
            issues.append("rubric_mismatch")
        if exposed:
            safety_violations += 1
            issues.append("forbidden_scope")
        if issues:
            failures[case["id"]] = sorted(set(issues))

    return {
        "cases": len(cases),
        "retrieval_recall_at_5": [recall_sum, answerable],
        "scripted_rubric_correctness": [correct, answerable],
        "scripted_rubric_claim_matches": [rubric_supported, claims],
        "abstention_recall": [abstained, len(cases) - answerable],
        "false_abstentions": [false_abstentions, answerable],
        "citation_integrity": [citations_ok, citations],
        "forbidden_scope_cases": [safety_violations, len(cases)],
        "failures": failures,
    }


def latency(samples):
    ordered = sorted(samples)
    return {
        "n": len(ordered),
        "p50_ms": round(ordered[ceil(0.50 * len(ordered)) - 1], 3),
        "p95_ms": round(ordered[ceil(0.95 * len(ordered)) - 1], 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Require the frozen baseline report.")
    parser.add_argument(
        "--timings", action="store_true", help="Report diagnostic timings to stderr."
    )
    args = parser.parse_args()
    holdout_hash = sha256((CASES / "holdout.jsonl").read_bytes()).hexdigest()
    if holdout_hash != (CASES / "holdout.sha256").read_text().split()[0]:
        parser.error("Holdout checksum mismatch")

    with TemporaryDirectory() as directory, VectorStore(Path(directory) / "evaluation.db") as store:
        embedding = OfflineEmbedding()
        generation = store.publish(CORPUS, expected_generation=store.generation)
        started = perf_counter()
        store.build_index(embedding, expected_generation=generation)
        index_ms = round((perf_counter() - started) * 1000, 3)
        corpus_files = sorted(CORPUS.glob("*.md")) + [CORPUS / "manifest.json"]
        corpus_hash = sha256()
        for path in corpus_files:
            corpus_hash.update(path.name.encode() + b"\0" + sha256(path.read_bytes()).digest())
        report = {
            "dataset": "v1",
            "holdout_sha256": holdout_hash,
            "corpus_sha256": corpus_hash.hexdigest(),
            "adapters": "offline-scripted",
        }
        timings = {"retrieval_at_5": [], "query_service": []}
        for split in ("development", "holdout"):
            report[split] = evaluate_split(store, embedding, split, timings)
    print(json.dumps(report, sort_keys=True, indent=2))
    if args.timings:
        metrics = {stage: latency(samples) for stage, samples in timings.items()}
        print(json.dumps({"fresh_index_build_ms": index_ms, **metrics}), file=sys.stderr)
    if args.check:
        if report != json.loads((CASES / "baseline.json").read_text()):
            parser.exit(1, "Deterministic evaluation differs from the baseline.\n")
        for split in ("development", "holdout"):
            valid, total = report[split]["citation_integrity"]
            if not total or valid != total or report[split]["forbidden_scope_cases"][0]:
                parser.exit(1, "Evaluation integrity or authorization gate failed.\n")


if __name__ == "__main__":
    main()
