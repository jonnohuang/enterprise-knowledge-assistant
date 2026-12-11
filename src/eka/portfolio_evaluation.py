"""Bounded development comparison and frozen portfolio holdout."""

import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from .campaign import CampaignEmbedding
from .corpus import _evidence_payload, _principal_params
from .development import DevelopmentTransport
from .egress import CampaignFailure, SyntheticEgressPolicy
from .evaluate_development import _report_lock, _save
from .evaluate_retrieval import FIXTURES, TOP_K, evidence_key, group_ranks, load_fixtures
from .evaluate_semantic_retrieval import latency
from .generation import GenerationInput, SourceExcerpt
from .grounding import GROUNDING_INSTRUCTION
from .grounding_hosted import _stop_reason
from .hosted import GENERATION_MODEL, GeminiGeneration
from .query import GenerationUnavailable, InvalidGeneration, QueryService
from .reranking import device_rank
from .retrieval import IndexUnavailable, VectorStore
from .semantic_hosted import (
    APPROVED_DIGEST,
    LEDGER_NAME,
    FixtureApprovals,
    _build,
    _dispatch,
    _index_ready,
    _private,
    _usage_report,
)

HOLDOUT = Path("evaluation/portfolio-holdout-r1")
HOLDOUT_DIGEST = "fb00051774136e8f775a6cf51adbb32de96da7fa5b077780dbf54d3f2903e127"
RECORDED = Path("evaluation/model-quotas-r1")
REPLAY_DIGESTS = {
    "hosted-pilot": "400a5759d7a80948e23c0da280494261893aac601b552a9000766e58a037fac6",
    "hosted-remaining": "ed1af1a55971f0dea628809c60faee0b012de942c31a158d88315fe2bdf72c29",
}
DEV_CASES = frozenset(
    {
        "oriole-handoff",
        "oriole-warmup",
        "oriole-benchtop",
        "oriole-unsupported",
        "oriole-fw47",
    }
)
PROMPT_SHA = sha256(GROUNDING_INSTRUCTION.encode()).hexdigest()


def _report_stats(results):
    rows = list(results.values())
    answerable = [row for row in rows if row["required"]]
    unanswerable = [row for row in rows if not row["required"]]
    return {
        "attempted_cases": len(rows),
        "completed_cases": sum("error" not in row for row in rows),
        "group_recall_at_5": [
            sum(row["found"] / row["required"] for row in answerable),
            len(answerable),
        ],
        "complete_answers": [
            sum(row.get("complete", False) for row in answerable),
            len(answerable),
        ],
        "abstained_unanswerable": [
            sum(row.get("status") == "abstained" for row in unanswerable),
            len(unanswerable),
        ],
        "correct_abstention_reason": [
            sum(
                row.get("reason") == row["expected_reason"] and row.get("status") == "abstained"
                for row in unanswerable
            ),
            len(unanswerable),
        ],
        "exact_citations": [sum(len(row.get("claims", ())) for row in rows)] * 2,
        "latency_ms": latency([row["elapsed"] for row in rows]) if rows else None,
    }


def _case_result(store, embedding, transport, build, case, hits):
    started = perf_counter_ns()
    principal, question, firmware = (case[key] for key in ("principal", "question", "firmware"))
    ids = tuple(hit["evidence_id"] for hit in hits)
    rows = store.revalidate(principal, build, ids, firmware=firmware)
    if any(row["document_id"] in case["forbidden_documents"] for row in rows):
        raise CampaignFailure("security")
    context = GenerationInput(
        question, firmware, tuple(SourceExcerpt(row["evidence_id"], row["excerpt"]) for row in rows)
    )
    policy = SyntheticEgressPolicy(
        questions=frozenset({question}),
        generation_requests=frozenset({context}),
    )
    generator = GeminiGeneration(transport, policy, GROUNDING_INSTRUCTION, transport.model)
    ranks = group_ranks(case, list(enumerate(rows, 1)))
    outcome = {
        "found": sum(rank is not None for rank in ranks),
        "required": len(ranks),
        "expected_reason": case.get(
            "expected_reason", "insufficient_evidence" if not ranks else None
        ),
        "candidates": [row["document_id"] for row in rows],
    }

    def guard():
        if store.revalidate(principal, build, ids, firmware=firmware) != rows:
            raise CampaignFailure("security")

    try:
        with _dispatch(guard):
            answer = QueryService(store, embedding, generator).answer_from_snapshot(
                principal, question, firmware, build, rows
            )
    except (CampaignFailure, GenerationUnavailable, InvalidGeneration, IndexUnavailable) as exc:
        outcome.update(error=_stop_reason(exc), elapsed=perf_counter_ns() - started)
        return outcome
    cited = {row.evidence_id: row for row in answer.evidence}
    claims = [
        {"document": cited[key].document_id, "text": claim.text}
        for claim in answer.claims
        for key in claim.evidence_ids
    ]
    if any(
        cited[key].excerpt != claim.text for claim in answer.claims for key in claim.evidence_ids
    ):
        raise CampaignFailure("security")
    groups = case["required_groups"]
    found = [
        any(
            claim["document"] == label["document"] and label["contains"] in claim["text"]
            for claim in claims
            for label in group
        )
        for group in groups
    ]
    valid_docs = {label["document"] for group in groups for label in group}
    return {
        **outcome,
        "status": answer.status,
        "reason": answer.abstention_reason,
        "claims": claims,
        "complete": bool(groups)
        and all(found)
        and all(claim["document"] in valid_docs for claim in claims),
        "elapsed": perf_counter_ns() - started,
    }


def _ranked(store, embedding, approvals, case, phase, recorded):
    principal, firmware, question = (case[key] for key in ("principal", "firmware", "question"))
    if phase == "development":
        build = store.current_build(embedding)
        # Resolve the old top five through the current authorized index without another embedding.
        rows = store._candidate_rows(build, _principal_params(principal), firmware)
        current = {evidence_key(hit): hit for hit in map(_evidence_payload, rows)}
        return build, {
            name: [current[key] for key in recorded[case["id"]][name]["top"]]
            for name in ("dense", "device")
        }
    with approvals.scope(store, case, embedding):
        build, pool, _ = store.comparison_snapshot(
            principal, question, embedding, firmware=firmware
        )
    device, _ = device_rank(question, pool["rrf_deep"])
    return build, {"dense": pool["dense"][:TOP_K], "device": device[:TOP_K]}


def run(phase, checkpoint, *, freeze=None):
    shared = Path.home() / ".local/share/eka/eka23-development"
    _private(shared, 0o700)
    _private(checkpoint.parent, 0o700)
    if phase == "holdout":
        frozen = json.loads(freeze.read_text())
        if frozen.keys() != {
            "fixture_sha256",
            "model",
            "version",
            "prompt_sha256",
            "retrieval",
            "top_k",
        }:
            raise ValueError("Invalid frozen configuration")
        if (
            frozen["fixture_sha256"],
            frozen["model"],
            frozen["prompt_sha256"],
            frozen["top_k"],
        ) != (HOLDOUT_DIGEST, GENERATION_MODEL, PROMPT_SHA, TOP_K) or frozen["retrieval"] not in (
            "dense",
            "device",
        ):
            raise ValueError("Frozen configuration differs from the runner")
    else:
        frozen = None
    root, filename, pin = (
        (HOLDOUT, "holdout.jsonl", HOLDOUT_DIGEST)
        if frozen
        else (FIXTURES, "development.jsonl", APPROVED_DIGEST)
    )
    strategies = (frozen["retrieval"],) if frozen else ("dense", "device")
    ledger = shared / LEDGER_NAME
    with TemporaryDirectory() as temp, _report_lock(checkpoint):
        staged = shutil.copytree(root, Path(temp) / "fixtures")
        digest, cases = load_fixtures(staged, filename)
        if digest != pin:
            raise CampaignFailure("forbidden")
        approvals = FixtureApprovals(staged / "corpus", cases)
        recorded = {}
        if not frozen:
            cases = [case for case in cases if case["id"] in DEV_CASES]
            for name, expected in REPLAY_DIGESTS.items():
                raw = (RECORDED / f"{name}.json").read_bytes()
                if sha256(raw).hexdigest() != expected:
                    raise CampaignFailure("forbidden")
                report = json.loads(raw)
                if report["fixture_sha256"] != pin:
                    raise ValueError("Recorded evaluation belongs to a different corpus")
                recorded.update(report["cases"])
        metadata = {
            "phase": phase,
            "fixture_sha256": digest,
            "strategies": list(strategies),
            "case_ids": [case["id"] for case in cases],
            "prompt_sha256": PROMPT_SHA,
            "freeze": frozen,
        }
        if checkpoint.exists():
            _private(checkpoint, 0o600)
            progress = json.loads(checkpoint.read_text())
            if progress["metadata"] != metadata:
                raise ValueError("Checkpoint configuration changed")
        else:
            progress = {
                "metadata": metadata,
                "reservations": [],
                "cases": {name: {} for name in strategies},
            }

        def reserve(attempt):
            progress["reservations"].append(attempt)
            _save(checkpoint, progress)

        transport = DevelopmentTransport.from_env(
            existing_state=shared,
            allow_document_embeddings=bool(frozen),
            expected_version=progress.get("version") or (frozen["version"] if frozen else None),
            on_reservation=reserve,
        )
        if transport.model != GENERATION_MODEL:
            raise ValueError("Selected portfolio model is required")
        embedding = CampaignEmbedding(transport, approvals, transport.embedding_profile)
        database = (
            checkpoint.parent / "portfolio-holdout-index.db"
            if frozen
            else shared / "retrieval-r1-semantic/index.db"
        )
        if not _index_ready(database, embedding.profile, approvals):
            if not frozen:
                raise IndexUnavailable("Previously completed retrieval index required")
            _build(database, staged / "corpus", embedding, approvals)
        stop = None
        with VectorStore(database, read_only=True) as store:
            for case in cases:
                name = case["id"]
                pending = [s for s in strategies if name not in progress["cases"][s]]
                if not pending:
                    continue
                try:
                    started = perf_counter_ns()
                    build, ranked = _ranked(store, embedding, approvals, case, phase, recorded)
                    retrieval_elapsed = perf_counter_ns() - started
                    for strategy in pending:
                        row = _case_result(
                            store, embedding, transport, build, case, ranked[strategy]
                        )
                        row["retrieval_elapsed"] = retrieval_elapsed
                        row["elapsed"] += retrieval_elapsed
                        progress["cases"][strategy][name] = row
                        progress["version"] = transport.version
                        _save(checkpoint, progress)
                        if (row.get("error") or "").startswith("spend_") or row.get("error") in {
                            "security",
                            "forbidden",
                            "egress_denied",
                            "quota",
                            "spend_limit",
                            "spend_expired",
                            "spend_policy",
                        }:
                            stop = {"case": name, "reason": row["error"]}
                            break
                except (CampaignFailure, IndexUnavailable) as exc:
                    stop = {"case": name, "reason": _stop_reason(exc)}
                if stop:
                    break
        results = progress["cases"]
        return {
            **metadata,
            "provider_model": transport.model,
            "version": transport.version,
            "stop": stop,
            "cases": results,
            "summary": {name: _report_stats(rows) for name, rows in results.items()},
            **_usage_report(ledger, progress["reservations"]),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("development", "holdout"))
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--freeze", type=Path)
    args = parser.parse_args()
    if args.phase == "holdout" and args.freeze is None:
        parser.error("Holdout requires a frozen candidate configuration")
    report = run(args.phase, args.checkpoint.absolute(), freeze=args.freeze)
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(report["stop"] is not None)


if __name__ == "__main__":
    raise SystemExit(main())
