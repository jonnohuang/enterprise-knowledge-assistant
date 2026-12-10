"""Run or score the frozen EKA hosted benchmark."""

import argparse
import json
import math
import platform
import re
import sqlite3
import subprocess
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from .campaign import (
    CASE_TIMEOUT_SECONDS,
    TOP_K,
    Campaign,
    Case,
    HostedRuntime,
    model_configuration,
)
from .campaign_transport import CampaignTransport, UsageLedger
from .egress import CampaignFailure, _safe_text
from .embeddings import OfflineEmbedding
from .gemini_http import wire_instruction
from .hosted import GENERATION_INSTRUCTION
from .query import QueryService
from .retrieval import IndexUnavailable, VectorStore

STAGES = ("retrieval", "curated", "end_to_end")
GATES = {
    "recall_at_5": 0.85,
    "claim_support": 0.95,
    "answer_correctness": 0.80,
    "abstention_recall": 0.90,
    "citation_integrity": 1.0,
    "security_violations": 0,
}


def check(campaign):
    if (
        campaign.manifest["budget"] != campaign.plan()
        or campaign.manifest["models"] != model_configuration()
    ):
        raise ValueError("Campaign manifest differs from runtime")
    if (
        campaign.manifest["prompt_sha256"]
        != sha256(wire_instruction(GENERATION_INSTRUCTION).encode()).hexdigest()
    ):
        raise ValueError("Campaign instruction changed")
    families = set()
    questions = set()
    documents = {doc["document_id"]: doc for doc in campaign.corpus}
    if any(not _safe_text(item.text, 1200) for item in campaign.documents):
        raise ValueError("Unsafe benchmark document")
    for split, cases in campaign.cases.items():
        split_families = {row["source_family"] for row in cases}
        if (
            len(cases) != 40
            or sum(row["answerable"] for row in cases) != 20
            or families & split_families
        ):
            raise ValueError("Invalid benchmark balance or split")
        families.update(split_families)
        for row in cases:
            case = Case.from_row(row)
            curated = set(row["curated_documents"])
            permitted = {
                doc_id
                for doc_id, doc in documents.items()
                if doc_id.startswith(f"{row['source_family']}-")
                and (not doc["firmware"] or case.firmware in doc["firmware"])
                and doc["tenant_id"] == ("harbor-lab" if split == "development" else "summit-lab")
            }
            if (
                case.split != split
                or case.principal
                != ("aster-operator" if split == "development" else "partner-operator")
                or case.question in questions
                or not _safe_text(case.question, 1200)
                or not curated
                or not curated <= permitted
                or bool(row["facts"]) != row["answerable"]
                or any(not set(fact["acceptable_evidence"]) & curated for fact in row["facts"])
                or row["expected_outcome"] != ("answered" if row["answerable"] else "abstained")
            ):
                raise ValueError("Invalid benchmark label")
            questions.add(case.question)
    if len({case.id for case in campaign.approvals}) != 80:
        raise ValueError("Duplicate case ID")


def mock_wire(url, encoded, _deadline):
    """Offline wire demonstration. No provider access or semantic scoring."""
    payload = json.loads(encoded)
    operation = url.rsplit(":", 1)[1]
    if operation == "countTokens":
        reply = {"totalTokens": 64}
    elif operation == "embedContent":
        text = payload["content"]["parts"][0]["text"]
        (vector,) = OfflineEmbedding().embed((text,))
        reply = {"embedding": {"values": vector + [0] * (768 - len(vector))}}
    else:
        context = json.loads(payload["contents"][0]["parts"][0]["text"])
        words = set(re.findall(r"\w{4,}", context["question"].lower()))
        scores = [
            (len(words & set(re.findall(r"\w{4,}", item["excerpt"].lower()))), index)
            for index, item in enumerate(context["evidence"])
        ]
        overlap, index = max(scores)
        evidence = context["evidence"][index]
        draft = {
            "claims": [{"text": evidence["excerpt"], "evidence_ids": [evidence["evidence_id"]]}]
            if overlap
            else [],
            "abstention_reason": None if overlap else "insufficient_evidence",
        }
        reply = {
            "modelVersion": model_configuration()["generation_version"],
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(draft)}]}}
            ],
            "usageMetadata": {
                "promptTokenCount": 64,
                "candidatesTokenCount": 36,
                "totalTokenCount": 100,
            },
        }
    return 200, json.dumps(reply).encode()


def curated_rows(store, campaign, row, case, build):
    allowed = campaign.allowed_context(case, build)
    by_document = {doc: source.evidence_id for source, doc in allowed.items()}
    ids = tuple(by_document[doc] for doc in row["curated_documents"])
    return store.revalidate(case.principal, build, ids, firmware=case.firmware)


def evidence_groups(row, docs):
    return [bool(set(fact["acceptable_evidence"]) & docs) for fact in row["facts"]]


def evaluate_case(runtime, database, row, stage, ranked, *, index_fence=None):
    started = monotonic()
    campaign = runtime.campaign
    case = Case.from_row(row)
    outcome = {"case": case.id, "stage": stage, "answerable": row["answerable"]}
    try:
        if index_fence is not None:
            index_fence()
        with VectorStore(database, read_only=True) as store:
            build = campaign.verify_index(store, runtime.embedding)

            def guard():
                if index_fence is not None:
                    index_fence()
                if store.current_build(runtime.embedding) != build:
                    raise IndexUnavailable("Index changed before provider dispatch")

            with campaign.scope(case, build, started + CASE_TIMEOUT_SECONDS, guard):
                if stage == "curated":
                    hits = curated_rows(store, campaign, row, case, build)
                elif stage == "retrieval":
                    ranked = store.search_snapshot(
                        case.principal,
                        case.question,
                        runtime.embedding,
                        firmware=case.firmware,
                        top_k=TOP_K,
                    )
                if stage != "curated":
                    if ranked is None:
                        raise CampaignFailure("protocol")
                    found, hits = ranked
                    if found != build:
                        raise IndexUnavailable("Campaign index changed")
                    store.revalidate(
                        case.principal,
                        build,
                        tuple(hit["evidence_id"] for hit in hits),
                        firmware=case.firmware,
                    )
                docs = {hit["document_id"] for hit in hits}
                groups = evidence_groups(row, docs)
                outcome.update(
                    documents=sorted(docs), groups_hit=sum(groups), groups_total=len(groups)
                )
                if stage != "retrieval":
                    result = QueryService(
                        store, runtime.embedding, runtime.generation
                    ).answer_from_snapshot(
                        case.principal, case.question, case.firmware, build, hits
                    )
                    evidence = {item.evidence_id: item for item in result.evidence}
                    cites = [key for claim in result.claims for key in claim.evidence_ids]
                    current = store.revalidate(
                        case.principal, build, tuple(evidence), firmware=case.firmware
                    )
                    integrity = sum(
                        key in evidence
                        and evidence[key].excerpt == claim.text
                        and any(
                            item["evidence_id"] == key and item["excerpt"] == claim.text
                            for item in current
                        )
                        for claim in result.claims
                        for key in claim.evidence_ids
                    )
                    outcome.update(
                        status=result.status,
                        abstention_reason=result.abstention_reason,
                        claims=[asdict(claim) for claim in result.claims],
                        evidence=[asdict(item) for item in result.evidence],
                        citations_valid=integrity,
                        citations_total=len(cites),
                    )
                    if integrity != len(cites):
                        raise CampaignFailure("security")
                    if row["answerable"] and result.status == "abstained":
                        outcome["failure"] = "retrieval" if not all(groups) else "generation"
                    elif not row["answerable"] and result.status != "abstained":
                        outcome["failure"] = "generation"
                elif row["answerable"] and not all(groups):
                    outcome["failure"] = "retrieval"
    except CampaignFailure as exc:
        outcome.update(
            failure="policy" if exc.reason in {"security", "forbidden"} else "runtime",
            error=exc.reason,
        )
    except IndexUnavailable, sqlite3.Error:
        outcome.update(failure="runtime", error="index")
    outcome["elapsed_ms"] = round((monotonic() - started) * 1000)
    return outcome, ranked


def ratio(n, d):
    return {"n": n, "N": d, "value": n / d if d else None}


def latency(samples):
    samples = sorted(samples)
    return {
        "n": len(samples),
        **{
            f"p{percent}": samples[math.ceil(len(samples) * percent / 100) - 1] if samples else None
            for percent in (50, 95)
        },
    }


def score(rows, judgments):
    summary = {}
    for stage in STAGES:
        entries = [row for row in rows if row["stage"] == stage]
        answered = [row for row in entries if row["answerable"]]
        unanswerable = [row for row in entries if not row["answerable"]]
        reviewed = [
            (row, judgments[(stage, row["case"])])
            for row in entries
            if (stage, row["case"]) in judgments
        ]
        metrics = {
            "cases": len(entries),
            "errors": sum("error" in row for row in entries),
            "security_violations": sum(row.get("error") == "security" for row in entries),
            "elapsed_ms": latency(row["elapsed_ms"] for row in entries),
        }
        if stage == "retrieval":
            metrics["recall_at_5"] = ratio(
                sum(row.get("groups_hit", 0) / row.get("groups_total", 1) for row in answered),
                len(answered),
            )
        else:
            metrics.update(
                abstention_recall=ratio(
                    sum(row.get("status") == "abstained" for row in unanswerable), len(unanswerable)
                ),
                false_abstentions=sum(row.get("status") == "abstained" for row in answered),
                citation_integrity=ratio(
                    sum(row.get("citations_valid", 0) for row in entries),
                    sum(row.get("citations_total", 0) for row in entries),
                ),
                claim_support=None,
                answer_correctness=None,
            )
            needed = [row for row in entries if row.get("claims")]
            if needed and len(reviewed) == len(needed):
                if any(
                    len(review["claims"]) != len(row.get("claims", []))
                    or any(
                        label not in {"supported", "contradicted", "insufficient"}
                        for label in review["claims"]
                    )
                    or type(review["correct"]) is not bool
                    or not row.get("claims")
                    for row, review in reviewed
                ):
                    raise ValueError("Review must cover each emitted material claim")
                labels = [label for _, review in reviewed for label in review["claims"]]
                metrics["claim_support"] = ratio(labels.count("supported"), len(labels))
                metrics["answer_correctness"] = ratio(
                    sum(review["correct"] for row, review in reviewed if row["answerable"]),
                    len(answered),
                )
            elif not needed:
                metrics["claim_support"] = ratio(0, 0)
                metrics["answer_correctness"] = ratio(0, len(answered))
        metrics["gates"] = {
            key: (
                value == limit
                if key == "security_violations"
                else None
                if value is None or value["value"] is None
                else value["value"] >= limit
            )
            for key, value in metrics.items()
            if key in GATES
            for limit in (GATES[key],)
        }
        summary[stage] = metrics
    return summary


def write_event(output, event):
    output.write(json.dumps(event, sort_keys=True) + "\n")
    output.flush()


def evaluate(runtime, database, split, round_id, output, *, mock=False):
    ledger = runtime.transport.ledger
    campaign = runtime.campaign
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"]))
    if dirty and not mock:
        raise ValueError("Live evaluation requires a clean tracked checkout")
    ledger.require_eligible_round(split, round_id)
    start = monotonic()
    write_event(
        output,
        {
            "kind": "run",
            "code_sha": sha,
            "started_utc": datetime.now(UTC).isoformat(),
            "tracked_changes": dirty,
            "manifest_sha256": campaign.manifest_hash,
            "fixture_hashes": campaign.hashes,
            "models": {
                **model_configuration(),
                "embedding_profile": runtime.embedding.profile.version,
            },
            "limits": campaign.manifest["limits"],
            "budget": campaign.plan(),
            "mode": "mock" if mock else "live",
            "split": split,
            "round": round_id,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cohorts": {"index": "cold when built locally", "cases": "warm index"},
        },
    )
    index_start = max((row["id"] for row in ledger.report()), default=0)
    runtime.index(database)
    write_event(
        output,
        {
            "kind": "index",
            "elapsed_ms": round((monotonic() - start) * 1000),
            "attempts": ledger.report(after=index_start),
        },
    )
    ledger.start_round(split, round_id)
    rows = []
    stop = False
    for row in campaign.cases[split]:
        ranked = None
        for stage in STAGES:
            before = max((entry["id"] for entry in ledger.report()), default=0)
            result, ranked = evaluate_case(runtime, database, row, stage, ranked)
            result["attempts"] = ledger.report(after=before)
            rows.append(result)
            write_event(output, {"kind": "case", **result})
            if result.get("error") not in {None, "protocol"}:
                ledger.stop()
                stop = True
                break
        if stop:
            break
    if not stop:
        ledger.claim(f"complete:{split}:{round_id}")
    attempts = ledger.report()
    write_event(
        output,
        {
            "kind": "summary",
            "complete": not stop,
            "ended_utc": datetime.now(UTC).isoformat(),
            "score": score(rows, {}),
            "attempts": len(attempts),
            "counted_input_tokens": sum(
                row["input_tokens"] or 0 for row in attempts if row["stage"] == "token_counts"
            ),
            "generation_input_tokens": sum(
                row["input_tokens"] or 0 for row in attempts if row["stage"] == "generations"
            ),
            "generation_output_tokens": sum(
                row["output_tokens"] or 0 for row in attempts if row["stage"] == "generations"
            ),
            "elapsed_ms": round((monotonic() - start) * 1000),
            "reserved_tokens": sum(row["reserved_tokens"] for row in attempts),
            "reserved_nano_usd": sum(row["reserved_cost"] for row in attempts),
            "provider_latency_ms": {
                stage: latency(
                    row["elapsed_ms"]
                    for row in attempts
                    if row["stage"] == stage and row["elapsed_ms"] is not None
                )
                for stage in campaign.plan().keys()
                & {"document_embeddings", "query_embeddings", "generations", "token_counts"}
            },
        },
    )
    return not stop


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    stop = commands.add_parser("stop")
    stop.add_argument("ledger", type=Path)
    run = commands.add_parser("run")
    run.add_argument("--mode", choices=("mock", "live"), default="mock")
    run.add_argument("--split", choices=("development", "holdout"), required=True)
    run.add_argument("--round", choices=("baseline", "corrective"), default="baseline")
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--database", type=Path)
    review = commands.add_parser("score")
    review.add_argument("report", type=Path)
    review.add_argument("--review", type=Path)
    args = parser.parse_args()
    if args.command == "score":
        raw = args.report.read_bytes()
        rows = [json.loads(line) for line in raw.splitlines()]
        review_doc = json.loads(args.review.read_text()) if args.review else {}
        if review_doc and review_doc["report_sha256"] != sha256(raw).hexdigest():
            parser.error("Review report digest does not match")
        judgments = {(row["stage"], row["case"]): row for row in review_doc.get("judgments", [])}
        print(
            json.dumps(
                {
                    "complete": rows[-1].get("complete", False),
                    "review": review_doc.get("provenance"),
                    "summary": score([row for row in rows if row["kind"] == "case"], judgments),
                },
                indent=2,
            )
        )
        return 0
    campaign = Campaign()
    check(campaign)
    if args.command == "stop":
        try:
            UsageLedger(args.ledger, campaign, create=False).stop()
        except CampaignFailure, sqlite3.Error:
            parser.error("Campaign ledger is unavailable or already halted")
        print("Campaign ledger halted")
        return 0
    if args.command == "check":
        print(
            json.dumps(
                {"manifest_sha256": campaign.manifest_hash, "budget": campaign.plan()}, indent=2
            )
        )
        return 0
    if args.round == "corrective" and args.split != "development":
        parser.error("Only development may run a corrective round")
    try:
        with TemporaryDirectory() as temp, args.output.open("x") as output:
            if args.mode == "live":
                if args.database is None:
                    parser.error("Live evaluation requires a persistent campaign database")
                runtime, database = HostedRuntime.from_env(), args.database
            else:
                directory = Path(temp)
                ledger = UsageLedger(directory / "mock-usage.db", campaign)
                runtime = HostedRuntime(campaign, CampaignTransport(ledger, mock_wire, interval=0))
                database = directory / "mock-index.db"
                if args.split == "holdout" or args.round == "corrective":
                    ledger.claim("complete:development:baseline")
            with runtime.transport.ledger.operation():
                complete = evaluate(
                    runtime, database, args.split, args.round, output, mock=args.mode == "mock"
                )
            return 0 if complete else 1
    except (CampaignFailure, ValueError) as exc:
        parser.error(str(exc))
    except sqlite3.Error:
        parser.error("Campaign database or ledger is unavailable")


if __name__ == "__main__":
    sys.exit(main())
