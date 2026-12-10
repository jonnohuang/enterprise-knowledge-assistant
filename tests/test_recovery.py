import json
from contextlib import closing
from dataclasses import replace
from hashlib import sha256

import pytest

from eka import recovery
from eka.campaign import Campaign, HostedRuntime
from eka.campaign_transport import CampaignTransport, UsageLedger
from eka.egress import CampaignFailure
from eka.evaluate_hosted import mock_wire
from eka.recovery_ledger import RecoveryLedger
from eka.run_recovery import (
    RecoveryRuntime,
    index_fence,
    load_decision,
    run_phase,
    validation_passed,
)


@pytest.fixture
def recovery_run(tmp_path, monkeypatch):
    campaign = Campaign()
    path = tmp_path / "usage.db"
    database = tmp_path / "index.db"
    original = UsageLedger(path, campaign)
    transport = CampaignTransport(original, mock_wire, interval=0)
    HostedRuntime(campaign, transport, live=True).index(database)
    original.start_round("development", "baseline")
    last = original.reserve("generations", 2560, 1_280_000)
    original.finish(last, 1, "unavailable", None, None)
    original.stop()
    with closing(original.connect()) as db:
        historical = [
            db.execute("SELECT * FROM campaign").fetchall(),
            db.execute("SELECT name FROM slots ORDER BY name").fetchall(),
            db.execute("SELECT * FROM attempts ORDER BY id").fetchall(),
        ]
    monkeypatch.setattr(recovery, "R1_ATTEMPTS", last)
    monkeypatch.setattr(recovery, "R1_LEDGER_ID", original.ledger_id)
    monkeypatch.setattr(recovery, "R1_INDEX", recovery.sha256_file(database))
    monkeypatch.setattr(
        recovery,
        "R1_HISTORY",
        sha256(json.dumps(historical, separators=(",", ":")).encode()).hexdigest(),
    )
    grant = recovery.RecoveryGrant("EAEP-synthetic-recovery", recovery.proposal_digest(), "a" * 40)
    ledger = RecoveryLedger(path, campaign, grant)
    runtime = RecoveryRuntime.build(campaign, CampaignTransport(ledger, mock_wire, interval=0))
    return runtime, database, original.report()


def validation_wire(url, encoded, deadline):
    status, raw = mock_wire(url, encoded, deadline)
    if not url.endswith(":generateContent"):
        return status, raw
    payload = json.loads(encoded)
    context = json.loads(payload["contents"][0]["parts"][0]["text"])
    question = context["question"]
    reason = (
        "insufficient_evidence"
        if "front and back" in question
        else "conflicting_evidence"
        if "compartment" in question
        else None
    )
    reply = json.loads(raw)
    reply["candidates"][0]["content"]["parts"][0]["text"] = json.dumps(
        {
            "claims": []
            if reason
            else [
                {"text": source["excerpt"], "evidence_ids": [source["evidence_id"]]}
                for source in context["evidence"]
            ],
            "abstention_reason": reason,
        }
    )
    return status, json.dumps(reply).encode()


def decision(path, phase, digest, **overrides):
    data = {"reviewer": "Synthetic Owner", "phase": phase, "report_sha256": digest}
    if phase == "validation":
        data["cases_correct_and_complete"] = dict.fromkeys(recovery.VALIDATION_CASES, True)
    else:
        data["freeze_configuration_for_holdout"] = True
    path.write_text(json.dumps({**data, **overrides}))
    return load_decision(path)


def test_no_activation_binding_prevents_live_transport(monkeypatch):
    from eka.run_recovery import authorized_run

    monkeypatch.setattr(recovery, "RECOVERY_REFERENCE", None)

    def unexpected(*args):
        pytest.fail("The disabled recovery tried to open live transport")

    monkeypatch.setattr(CampaignTransport, "live", unexpected)
    with pytest.raises(ValueError, match="Explicit EAEP"):
        authorized_run("validation", None, None)


def test_grant_requires_exact_code_plan_and_private_file(tmp_path, monkeypatch):
    monkeypatch.setattr(recovery, "R1_ROOT", tmp_path)
    monkeypatch.setattr(recovery, "RECOVERY_REFERENCE", "EAEP-synthetic-recovery")

    def git(cmd, **kwargs):
        return "b" * 40 + "\n" if cmd[1] == "rev-parse" else b""

    monkeypatch.setattr(recovery.subprocess, "check_output", git)
    path = tmp_path / "recovery-authorization.json"
    grant = recovery.RecoveryGrant(
        recovery.RECOVERY_REFERENCE, recovery.proposal_digest(), "b" * 40
    )
    path.write_text(json.dumps(vars(grant)))
    path.chmod(0o640)
    with pytest.raises(ValueError, match="private"):
        recovery.load_grant()
    path.chmod(0o600)
    assert recovery.load_grant() == grant
    for field in ("reference", "proposal_sha256", "execution_sha"):
        path.write_text(json.dumps({**vars(grant), field: "wrong"}))
        with pytest.raises(ValueError, match="does not match"):
            recovery.load_grant()


def test_phase_order_and_report_bound_recovery_preserves_original(recovery_run, tmp_path):
    runtime, database, original = recovery_run
    ledger = runtime.transport.ledger
    runtime.transport._wire = validation_wire
    for phase in ("development", "holdout"):
        with pytest.raises(CampaignFailure), ledger.phase(phase):
            pytest.fail("Started a phase out of order")
    with pytest.raises(CampaignFailure):
        ledger.reserve("token_counts", 0, 0)
    assert ledger.report() == original

    validation = tmp_path / "validation.jsonl"
    assert run_phase(runtime, database, "validation", validation) == 0
    rows = [json.loads(line) for line in validation.read_text().splitlines()]
    assert rows[-1]["eligible_for_owner_decision"]
    assert rows[-1]["attempts"] == 8
    digest = recovery.sha256_file(validation)
    with pytest.raises(ValueError, match="phase gate"):
        decision(tmp_path / "bad.json", "validation", digest, cases_correct_and_complete={})
    good = decision(tmp_path / "validation.json", "validation", digest)
    with pytest.raises(CampaignFailure), ledger.phase("validation"):
        pytest.fail("Replayed validation")
    with (
        pytest.raises(CampaignFailure),
        ledger.phase("development", replace(good, report_digest="0" * 64)),
    ):
        pytest.fail("Accepted a different report")
    with pytest.raises(CampaignFailure), ledger.phase("holdout", good):
        pytest.fail("Opened holdout before development")
    changed = RecoveryLedger(
        ledger.path, runtime.campaign, replace(ledger.grant, execution_sha="b" * 40)
    )
    with pytest.raises(CampaignFailure), changed.phase("development", good):
        pytest.fail("Mixed execution configurations")

    runtime.transport._wire = mock_wire
    development = tmp_path / "development.jsonl"
    assert run_phase(runtime, database, "development", development, good) == 0
    frozen = decision(
        tmp_path / "development.json", "development", recovery.sha256_file(development)
    )
    holdout = tmp_path / "holdout.jsonl"
    assert run_phase(runtime, database, "holdout", holdout, frozen) == 0
    assert len(ledger.report(after=recovery.R1_ATTEMPTS)) == 488
    assert ledger.report()[: len(original)] == original
    assert recovery.sha256_file(database) == recovery.R1_INDEX
    with closing(ledger.connect()) as db:
        recovery.verify_history(db)
        assert db.execute("SELECT halted FROM campaign").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM recovery_activation").fetchone() == (1,)


def test_interruption_keeps_partial_reservations_and_denies_replay(recovery_run):
    runtime, _, original = recovery_run
    ledger = runtime.transport.ledger
    with pytest.raises(SystemExit), ledger.phase("validation"):
        ledger.reserve("token_counts", 0, 0)
        raise SystemExit
    reopened = RecoveryLedger(ledger.path, runtime.campaign, ledger.grant)
    with pytest.raises(CampaignFailure), reopened.phase("validation"):
        pytest.fail("An interrupted phase became replayable")
    assert reopened.report()[: len(original)] == original
    assert reopened.report()[-1]["outcome"] == "unknown"


def test_phase_limits_count_consumed_reservations_and_protect_history(recovery_run):
    runtime, _, original = recovery_run
    ledger = runtime.transport.ledger
    with ledger.phase("validation"):
        with pytest.raises(CampaignFailure, match="failed"):
            ledger.reserve("document_embeddings", 256, 38_400)
        with pytest.raises(CampaignFailure):
            ledger.finish(original[-1]["id"], 0, "ok", None, None)
        for _ in range(4):
            ledger.reserve("token_counts", 0, 0)
        with pytest.raises(CampaignFailure) as error:
            ledger.reserve("token_counts", 0, 0)
        assert error.value.reason == "exhausted"
        with pytest.raises(CampaignFailure):
            ledger.record_result("0" * 64, eligible=True)
    assert ledger.report()[: len(original)] == original


@pytest.mark.parametrize(
    ("budget_kind", "key", "value"),
    [
        ("campaign", "attempts", 161),
        ("recovery", "reserved_tokens", 2559),
        ("recovery", "reserved_nano_usd", 1_279_999),
    ],
)
def test_aggregate_reservations_include_prior_usage(recovery_run, budget_kind, key, value):
    runtime, _, _ = recovery_run
    ledger = runtime.transport.ledger
    budget = ledger.budget if budget_kind == "campaign" else ledger.plan["total"]
    budget[key] = value
    with ledger.phase("validation"):
        with pytest.raises(CampaignFailure) as error:
            ledger.reserve("generations", 2560, 1_280_000)
        assert error.value.reason == "exhausted"


def test_503_attempt_stops_recovery_without_retry(recovery_run, tmp_path):
    runtime, database, original = recovery_run
    ledger = runtime.transport.ledger

    def wire(url, payload, deadline):
        if url.endswith(":generateContent"):
            return 503, b"redacted"
        return mock_wire(url, payload, deadline)

    runtime.transport._wire = wire
    assert run_phase(runtime, database, "validation", tmp_path / "unavailable.jsonl") == 1
    attempts = ledger.report(after=recovery.R1_ATTEMPTS)
    assert [row["outcome"] for row in attempts] == ["ok", "unavailable"]
    assert ledger.report()[: len(original)] == original
    with closing(ledger.connect()) as db:
        assert db.execute("SELECT reason, last_attempt FROM recovery_stop").fetchone() == (
            "unavailable",
            attempts[-1]["id"],
        )
    with pytest.raises(CampaignFailure), ledger.phase("validation"):
        pytest.fail("A stopped recovery became replayable")


def test_index_fence_detects_changes_and_never_creates_files(recovery_run, tmp_path):
    _, database, _ = recovery_run
    guard = index_fence(database)
    journal = database.with_name(database.name + "-wal")
    journal.touch()
    with pytest.raises(CampaignFailure) as error:
        guard()
    assert error.value.reason == "index"
    with pytest.raises(CampaignFailure):
        index_fence(tmp_path / "missing.db")
    assert not (tmp_path / "missing.db").exists()


@pytest.mark.parametrize("change", ["protocol", "wrong_reason", "missing_group", "bad_citation"])
def test_validation_requires_every_expected_outcome(recovery_run, tmp_path, change):
    runtime, database, _ = recovery_run
    runtime.transport._wire = validation_wire
    report = tmp_path / "validation.jsonl"
    assert run_phase(runtime, database, "validation", report) == 0
    rows = [
        json.loads(line) for line in report.read_text().splitlines() if '"kind": "case"' in line
    ]
    if change == "protocol":
        rows[2]["error"] = "protocol"
    elif change == "wrong_reason":
        rows[3]["abstention_reason"] = "insufficient_evidence"
    elif change == "missing_group":
        rows[1]["evidence"].pop()
    else:
        rows[0]["citations_valid"] = 0
    labels = {row["id"]: row for row in runtime.campaign.cases["development"]}
    assert not validation_passed(rows, labels)


def test_complete_report_with_missing_fact_cannot_open_development(recovery_run, tmp_path):
    runtime, database, _ = recovery_run

    def incomplete(url, encoded, deadline):
        status, raw = validation_wire(url, encoded, deadline)
        if url.endswith(":generateContent"):
            reply = json.loads(raw)
            part = reply["candidates"][0]["content"]["parts"][0]
            draft = json.loads(part["text"])
            if len(draft["claims"]) == 2:
                draft["claims"].pop()
                part["text"] = json.dumps(draft)
                raw = json.dumps(reply).encode()
        return status, raw

    runtime.transport._wire = incomplete
    report = tmp_path / "validation.jsonl"
    assert run_phase(runtime, database, "validation", report) == 1
    summary = json.loads(report.read_text().splitlines()[-1])
    assert summary["complete"] and not summary["eligible_for_owner_decision"]
    approved = decision(tmp_path / "approval.json", "validation", recovery.sha256_file(report))
    with pytest.raises(CampaignFailure), runtime.transport.ledger.phase("development", approved):
        pytest.fail("Owner approval bypassed a deterministic validation failure")


def test_historical_tampering_blocks_reservation(recovery_run):
    runtime, _, _ = recovery_run
    ledger = runtime.transport.ledger
    with ledger.phase("validation"):
        with closing(ledger.connect()) as db, db:
            db.execute("UPDATE attempts SET elapsed_ms=0 WHERE id = ?", (recovery.R1_ATTEMPTS,))
        with pytest.raises(CampaignFailure) as error:
            ledger.reserve("token_counts", 0, 0)
        assert error.value.reason == "security"
        assert len(ledger.report()) == recovery.R1_ATTEMPTS
