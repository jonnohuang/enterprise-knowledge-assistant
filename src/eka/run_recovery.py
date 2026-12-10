"""Run one gated recovery phase against the existing index."""

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import file_digest, sha256
from pathlib import Path
from stat import S_ISREG

from . import recovery
from .campaign import PROFILE, Campaign
from .campaign_transport import CampaignTransport
from .egress import CampaignFailure
from .evaluate_hosted import STAGES, check, evaluate_case, score, write_event
from .hosted import RECOVERY_INSTRUCTION, GeminiEmbedding, GeminiGeneration
from .recovery_ledger import RecoveryLedger
from .retrieval import VectorStore

_ABSTENTIONS = {
    "reed-missing-fact": "insufficient_evidence",
    "reed-conflicting": "conflicting_evidence",
}


@dataclass(frozen=True)
class PhaseDecision:
    phase: str
    report_digest: str
    file_digest: str


def load_decision(path):
    raw = path.read_bytes()
    data = json.loads(raw)
    if type(data) is not dict:
        raise ValueError("Invalid recovery decision")
    phase = data.get("phase")
    reviewer, report = data.get("reviewer"), data.get("report_sha256")
    if (
        type(reviewer) is not str
        or not reviewer.strip()
        or type(report) is not str
        or len(report) != 64
        or any(char not in "0123456789abcdef" for char in report)
    ):
        raise ValueError("Recovery decision requires an owner and report SHA-256")
    if phase == "validation":
        expected = {key: True for key in recovery.VALIDATION_CASES}
        cases = data.get("cases_correct_and_complete")
        approved = (
            type(cases) is dict
            and cases.keys() == expected.keys()
            and all(value is True for value in cases.values())
        )
    else:
        approved = phase == "development" and data.get("freeze_configuration_for_holdout") is True
    if not approved:
        raise ValueError("Recovery decision does not pass the phase gate")
    return PhaseDecision(phase, report, sha256(raw).hexdigest())


@dataclass
class RecoveryRuntime:
    campaign: Campaign
    transport: CampaignTransport
    embedding: GeminiEmbedding
    generation: GeminiGeneration

    @classmethod
    def build(cls, campaign, transport):
        return cls(
            campaign,
            transport,
            GeminiEmbedding(transport, campaign, PROFILE),
            GeminiGeneration(transport, campaign, RECOVERY_INSTRUCTION),
        )


def index_fence(path: Path):
    def snapshot():
        try:
            info = path.lstat()
            if (
                path.resolve() == path
                and S_ISREG(info.st_mode)
                and not any(
                    os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")
                )
            ):
                return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
        except OSError:
            pass
        raise CampaignFailure("index")

    before = snapshot()
    if recovery.sha256_file(path) != recovery.R1_INDEX:
        raise CampaignFailure("index")

    def guard():
        if snapshot() != before:
            raise CampaignFailure("index")

    guard()
    return guard


def validation_passed(rows, labels):
    if [row["case"] for row in rows] != list(recovery.VALIDATION_CASES):
        return False
    for row in rows:
        case = labels[row["case"]]
        if row["stage"] != "curated" or row.get("error"):
            return False
        if not case["answerable"]:
            if (
                row.get("status") != "abstained"
                or row.get("abstention_reason") != _ABSTENTIONS[row["case"]]
            ):
                return False
            if row.get("claims") != [] or row.get("citations_total") != 0:
                return False
            continue
        docs = {item["document_id"] for item in row.get("evidence", ())}
        groups = [set(fact["acceptable_evidence"]) for fact in case["facts"]]
        if (
            row.get("status") != "answered"
            or not row.get("citations_total")
            or row["citations_valid"] != row["citations_total"]
            or any(len(claim["evidence_ids"]) != 1 for claim in row["claims"])
            or not all(group & docs for group in groups)
            or not docs <= set.union(*groups)
        ):
            return False
    return True


def run_phase(runtime, database, name, output, decision=None):
    ledger = runtime.transport.ledger
    guard = index_fence(database)
    with VectorStore(database, read_only=True) as store:
        runtime.campaign.verify_index(store, runtime.embedding)
    # Exclusive creation avoids overwriting prior evidence, even if a phase is ineligible.
    with os.fdopen(os.open(output, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600), "w+") as stream:
        with ledger.phase(name, decision) as start_after:
            try:
                return _run_claimed(
                    runtime, database, name, stream, output.parent, decision, start_after, guard
                )
            except BaseException:
                ledger.stop("interrupted")
                raise


def _run_claimed(runtime, database, name, stream, directory, decision, start_after, guard):
    split = "holdout" if name == "holdout" else "development"
    labels = {row["id"]: row for row in runtime.campaign.cases[split]}
    selected = recovery.VALIDATION_CASES if name == "validation" else tuple(labels)
    stages = ("curated",) if name == "validation" else STAGES
    ledger = runtime.transport.ledger
    write_event(
        stream,
        {
            "kind": "run",
            "mode": "recovery",
            "phase": name,
            "split": split,
            "round": "recovery",
            "code_sha": ledger.grant.execution_sha,
            "authorization": ledger.grant.reference,
            "proposal_sha256": ledger.grant.proposal_sha256,
            "manifest_sha256": runtime.campaign.manifest_hash,
            "fixture_hashes": runtime.campaign.hashes,
            "index_sha256": recovery.R1_INDEX,
            "prior_decision_sha256": decision.file_digest if decision else None,
            "generation_instruction_sha256": ledger.plan["generation_instruction_sha256"],
            "models": ledger.plan["models"],
            "phase_budget": ledger.plan["phase_budgets"][name],
            "started_utc": datetime.now(UTC).isoformat(),
        },
    )
    rows = []
    last_attempt = start_after
    for case_id in selected:
        ranked = None
        for stage in stages:
            result, ranked = evaluate_case(
                runtime,
                database,
                labels[case_id],
                stage,
                ranked,
                index_fence=guard,
            )
            result["attempts"] = ledger.report(after=last_attempt)
            if result["attempts"]:
                last_attempt = result["attempts"][-1]["id"]
            rows.append(result)
            write_event(stream, {"kind": "case", **result})
            if result.get("error") not in {None, "protocol"}:
                ledger.stop(result["error"])
                break
        else:
            continue
        break
    complete = len(rows) == len(selected) * len(stages) and not any(
        row.get("error") not in {None, "protocol"} for row in rows
    )
    eligible = complete and (name != "validation" or validation_passed(rows, labels))
    attempts = ledger.report(after=start_after)
    write_event(
        stream,
        {
            "kind": "summary",
            "complete": complete,
            "eligible_for_owner_decision": eligible,
            "score": score(rows, {}),
            "attempts": len(attempts),
            "reserved_tokens": sum(row["reserved_tokens"] for row in attempts),
            "reserved_nano_usd": sum(row["reserved_cost"] for row in attempts),
            "ended_utc": datetime.now(UTC).isoformat(),
        },
    )
    os.fsync(stream.fileno())
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    stream.seek(0)
    digest = file_digest(stream.buffer, "sha256").hexdigest()
    ledger.record_result(digest, eligible=eligible)
    print(f"Recovery {name} report SHA-256 {digest}")
    return 0 if eligible else 1


def authorized_run(name, output, decision_path):
    grant = recovery.load_grant()
    root = recovery.R1_ROOT
    ledger_path, database = root / "usage.db", root / "index.db"
    campaign = Campaign()
    check(campaign)
    ledger = RecoveryLedger(ledger_path, campaign, grant)
    if name is None:
        ledger.stop("operator")
        return 0
    recovery.verify(ledger_path, database, root / "development.jsonl")
    decision = load_decision(decision_path) if decision_path else None
    transport = CampaignTransport.live(ledger, os.environ.get("GEMINI_API_KEY", ""))
    runtime = RecoveryRuntime.build(campaign, transport)
    return run_phase(runtime, database, name, output, decision)
