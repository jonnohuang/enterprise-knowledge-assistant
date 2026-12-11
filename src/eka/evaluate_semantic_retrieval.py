"""Paired retrieval and bounded reranking on the accepted retrieval-r1 development set."""

import argparse
import json
import math
import platform
import sqlite3
from collections import Counter, defaultdict
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from .egress import CampaignFailure, EgressDenied
from .embeddings import EmbeddingEgressDenied, OfflineEmbedding
from .evaluate_retrieval import FIXTURES, TOP_K, evidence_key, group_ranks, load_fixtures
from .evaluation_status import completion
from .hosted import HostedFailure
from .reranking import device_rank, multipart_rank
from .retrieval import EvidenceUnavailable, IndexUnavailable, VectorStore

METHODS = ("dense", "sparse", "rrf_shallow", "rrf", "rrf_deep", "device", "multipart")


def latency(samples):
    ordered = sorted(samples)
    return {
        "n": len(ordered),
        "p50": round(median(ordered) / 1_000_000, 3),
        "p95": round(ordered[math.ceil(0.95 * len(ordered)) - 1] / 1_000_000, 3),
    }


def select_cases(fixtures, split):
    if split == "development":
        return fixtures
    return [case for case in fixtures if case["pilot"] == (split == "pilot")]


def rank_case(store, embedding, case, scope):
    principal, firmware, question = (case[key] for key in ("principal", "firmware", "question"))
    start = perf_counter_ns()
    with scope(store, case):
        build, ranked, stages = store.comparison_snapshot(
            principal, question, embedding, firmware=firmware
        )
    candidates_done = perf_counter_ns()
    candidates = {hit["evidence_id"]: hit for pool in ranked.values() for hit in pool}
    if build is None:
        raise CampaignFailure("forbidden")
    current = store.revalidate(principal, build, tuple(candidates), firmware=firmware)
    forbidden = set(case["forbidden_documents"])
    if any(
        row["document_id"] in forbidden
        or row != {k: v for k, v in candidates[row["evidence_id"]].items() if k != "score"}
        for row in current
    ):
        raise CampaignFailure("security")
    revalidated = perf_counter_ns()
    # Expose only current, authorized evidence to the rerankers and per-case report.
    ranked["device"], device_terms = device_rank(question, ranked["rrf_deep"])
    device_done = perf_counter_ns()
    ranked["multipart"] = multipart_rank(question, ranked["device"], device_terms, top_k=TOP_K)
    multipart_done = perf_counter_ns()
    if store.current_build(embedding) != build:
        raise CampaignFailure("index")
    stages.update(
        authorization=revalidated - candidates_done,
        device=device_done - revalidated,
        multipart=multipart_done - device_done,
        paired_total=perf_counter_ns() - start,
    )
    return ranked, stages


def score_case(case, ranked):
    wrong_device = set(case["irrelevant_documents"])
    result = {}
    for name, pool in ranked.items():
        top = pool[:TOP_K]
        result[name] = {
            "top": [evidence_key(hit) for hit in top],
            "group_ranks": group_ranks(case, list(enumerate(top, start=1))),
            "pool_group_ranks": group_ranks(case, list(enumerate(pool, start=1))),
            "judged_relevant_hits": sum(
                any(rank is not None for rank in group_ranks(case, [(1, hit)])) for hit in top
            ),
            "targeted_wrong_device_hits": (
                [sum(hit["document_id"] in wrong_device for hit in top), len(top)]
                if wrong_device
                else [0, 0]
            ),
            "pool_hits": len(pool),
        }
    return result


def paired_summary(cases):
    summary = {}
    for name in METHODS:
        rows = [row[name] for row in cases.values()]
        answerable = [row for row in rows if row["group_ranks"]]
        multipart = [row for row in rows if len(row["group_ranks"]) > 1]
        groups = [rank for row in rows for rank in row["group_ranks"]]
        pool_groups = [rank for row in rows for rank in row["pool_group_ranks"]]
        deltas = Counter()
        for row in cases.values():
            for before, after in zip(
                row["dense"]["group_ranks"], row[name]["group_ranks"], strict=True
            ):
                deltas["gained_at_5"] += before is None and after is not None
                deltas["lost_at_5"] += before is not None and after is None
                delta = (before or TOP_K + 1) - (after or TOP_K + 1)
                deltas["rank_up"] += delta > 0
                deltas["rank_down"] += delta < 0
                deltas["rank_unchanged"] += delta == 0
        summary[name] = {
            "macro_group_recall_at_5": [
                sum(
                    sum(rank is not None for rank in row["group_ranks"]) / len(row["group_ranks"])
                    for row in answerable
                ),
                len(answerable),
            ],
            "groups_at_5": [sum(rank is not None for rank in groups), len(groups)],
            "pool_groups": [sum(rank is not None for rank in pool_groups), len(pool_groups)],
            "complete_multipart": [
                sum(None not in row["group_ranks"] for row in multipart),
                len(multipart),
            ],
            "judged_relevant_hits_at_5": [
                sum(row["judged_relevant_hits"] for row in answerable),
                sum(len(row["top"]) for row in answerable),
            ],
            "targeted_wrong_device_hits_at_5": [
                sum(row["targeted_wrong_device_hits"][i] for row in rows) for i in range(2)
            ],
            "paired_vs_dense": dict(deltas),
            "scope_violations_among_completed": [0, len(rows)],
        }
    return summary


def benchmark(
    database,
    embedding,
    fixtures,
    *,
    repeats=1,
    scope=lambda *_: nullcontext(),
):
    cases = {}
    timings = defaultdict(list)
    failure = {}
    with VectorStore(database, read_only=True) as store:
        for case in fixtures:
            case_timings = defaultdict(list)
            previous = None
            finished = 0
            try:
                for _ in range(repeats):
                    ranked, stages = rank_case(store, embedding, case, scope)
                    scores = score_case(case, ranked)
                    if previous is not None and previous != scores:
                        raise ValueError("Paired ranking changed during timing")
                    previous = scores
                    finished += 1
                    for name, elapsed in stages.items():
                        case_timings[name].append(elapsed)
            except (
                CampaignFailure,
                HostedFailure,
                IndexUnavailable,
                EgressDenied,
                EmbeddingEgressDenied,
            ) as exc:
                if isinstance(exc, (EgressDenied, EmbeddingEgressDenied)):
                    reason = "egress_denied"
                elif isinstance(exc, EvidenceUnavailable):
                    reason = "security"
                elif isinstance(exc, IndexUnavailable):
                    reason = "index"
                else:
                    reason = exc.reason
                failure = {"stop_reason": reason, "stopped_at_case": case["id"]}
                break
            cases[case["id"]] = previous
            for name, samples in case_timings.items():
                timings[name].extend(samples)
    return {
        "cases": cases,
        "comparison": paired_summary(cases),
        "latency_ms": {stage: latency(samples) for stage, samples in timings.items()},
        "execution": completion(
            len(fixtures),
            len(cases),
            reason=failure.get("stop_reason"),
            case=failure.get("stopped_at_case"),
            completed_repeats=finished if failure else None,
        ),
        **failure,
    }


def report_header(digest, profile, split):
    return {
        "schema": "eka-semantic-retrieval-r2",
        "fixture_sha256": digest,
        "embedding_profile": asdict(profile),
        "split": split,
        "top_k": TOP_K,
        "environment": {
            "machine": platform.machine(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "system": platform.system(),
        },
    }


def offline(split, repeats, root=FIXTURES):
    digest, fixtures = load_fixtures(root)
    embedding = OfflineEmbedding()
    with TemporaryDirectory() as directory:
        database = Path(directory) / "offline.db"
        with VectorStore(database) as store:
            generation = store.publish(root / "corpus", expected_generation=0)
            store.build_index(embedding, expected_generation=generation)
        return {
            **report_header(digest, embedding.profile, split),
            **benchmark(database, embedding, select_cases(fixtures, split), repeats=repeats),
            "provider_attempts": 0,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("pilot", "remaining", "development"), default="pilot")
    parser.add_argument("--repeats", type=int, choices=range(1, 101), default=1, metavar="1..100")
    parser.add_argument("--gemini", action="store_true", help="Use the standing development ledger")
    args = parser.parse_args()
    if args.gemini and args.repeats != 1:
        parser.error("Hosted comparisons use one shared query embedding per case")
    if args.gemini and args.split == "development":
        parser.error("Run the hosted pilot before considering the remaining development cases")
    if args.gemini:
        from .semantic_hosted import hosted

        report = hosted(args.split)
    else:
        report = offline(args.split, args.repeats)
    print(json.dumps(report, indent=2, sort_keys=True))
    return int("stop_reason" in report)


if __name__ == "__main__":
    raise SystemExit(main())
