import json
import secrets
from contextlib import closing
from dataclasses import replace
from io import StringIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_api import exchange

from eka import campaign as campaign_module
from eka import campaign_transport
from eka.api import DemoConfig, create_app
from eka.campaign import MIN_ATTEMPT_INTERVAL_SECONDS, Campaign, HostedRuntime, LiveAllowance
from eka.campaign_transport import CampaignTransport, UsageLedger
from eka.egress import CampaignFailure
from eka.evaluate_hosted import check, evaluate, mock_wire, score
from eka.retrieval import VectorStore


@pytest.fixture
def runtime(tmp_path):
    campaign = Campaign()
    check(campaign)
    ledger = UsageLedger(tmp_path / "usage.db", campaign)
    runtime = HostedRuntime(campaign, CampaignTransport(ledger, mock_wire, interval=0))
    demo = campaign.manifest["browser_demo"]
    config = DemoConfig(
        "test", tmp_path / "db", demo["principal"], secrets.token_urlsafe(32), provider="gemini"
    )
    return runtime, config


def http(app, config, path, body=None, *, authorized=True):
    headers = {"Content-Type": "application/json"}
    if authorized:
        headers["Authorization"] = "Bearer " + config.token
    status, _, data = exchange(
        app,
        path,
        method="POST" if body is not None else "GET",
        headers=headers,
        chunks=[json.dumps(body).encode()] if body is not None else [],
    )
    return status, json.loads(data)


def demo_body(runtime):
    case = runtime.campaign.manifest["browser_demo"]
    return {key: case[key] for key in ("question", "firmware") if case[key] is not None}


def test_normal_hosted_routes_and_restart(runtime, caplog):
    runtime, config = runtime
    app = create_app(config, hosted=runtime)
    with VectorStore(config.database):
        pass
    assert http(app, config, "/readyz")[0] == 503
    index = runtime.index(config.database)
    assert runtime.index(config.database) == index
    ledger = runtime.transport.ledger
    assert len(ledger.report()) == 160
    assert http(app, config, "/readyz")[0] == 200
    assert http(create_app(replace(config, provider="offline")), config, "/readyz")[0] == 503
    body = demo_body(runtime)
    assert http(app, config, "/v1/query", body, authorized=False)[0] == 401
    assert http(app, config, "/v1/query", {**body, "firmware": "8.2"})[0] == 403
    assert http(app, config, "/v1/query", {"question": "pii-canary unrelated question"})[0] == 403
    assert len(ledger.report()) == 160
    with caplog.at_level("INFO", logger="eka.runtime"):
        status, answer = http(app, config, "/v1/query", body)
    assert status == 200
    assert answer["status"] == "answered"
    assert len(ledger.report()) == 164
    source = answer["evidence"][0]
    assert http(app, config, source["url"]) == (200, source)
    foreign = create_app(replace(config, principal_id="partner-operator"), hosted=runtime)
    assert http(foreign, config, source["url"])[0] == 404
    assert not any(
        value in caplog.text for value in (body["question"], source["excerpt"], config.token)
    )
    restarted_ledger = UsageLedger(ledger.path, runtime.campaign, create=False)
    restarted = HostedRuntime(
        runtime.campaign, CampaignTransport(restarted_ledger, mock_wire, interval=0)
    )
    assert http(create_app(config, hosted=restarted), config, "/v1/query", body)[0] == 429
    assert len(ledger.report()) == 164


def test_generation_count_is_fenced_again_before_inference(runtime):
    runtime, config = runtime
    runtime.index(config.database)

    def revoke(url, encoded, deadline):
        if "flash-lite:countTokens" in url:
            with VectorStore(config.database) as store:
                store.delete("harbor-lab", "reed-quick", expected_generation=store.generation)
        assert not url.endswith(":generateContent")
        return mock_wire(url, encoded, deadline)

    runtime.transport._wire = revoke
    assert (
        http(create_app(config, hosted=runtime), config, "/v1/query", demo_body(runtime))[0] == 503
    )
    assert len(runtime.transport.ledger.report()) == 163
    with pytest.raises(CampaignFailure):
        UsageLedger(runtime.transport.ledger.path, runtime.campaign, create=False)


def test_forged_provider_citation_stops_persistently(runtime):
    runtime, config = runtime
    runtime.index(config.database)

    def forged(url, encoded, deadline):
        status, raw = mock_wire(url, encoded, deadline)
        if url.endswith(":generateContent"):
            reply = json.loads(raw)
            part = reply["candidates"][0]["content"]["parts"][0]
            draft = json.loads(part["text"])
            draft["claims"][0]["evidence_ids"] = ["0" * 64]
            part["text"] = json.dumps(draft)
            raw = json.dumps(reply).encode()
        return status, raw

    runtime.transport._wire = forged
    response, envelope = http(
        create_app(config, hosted=runtime), config, "/v1/query", demo_body(runtime)
    )
    assert response == 503
    assert envelope["error"]["code"] == "unavailable"
    assert runtime.transport.ledger.report()[-1]["outcome"] == "security"


def test_provider_timeout_never_returns_answer(runtime, monkeypatch):
    runtime, config = runtime
    runtime.index(config.database)
    real_clock = campaign_transport.monotonic
    delta = 0

    def late(url, encoded, deadline):
        nonlocal delta
        response = mock_wire(url, encoded, deadline)
        if url.endswith(":generateContent"):
            remaining = deadline - real_clock()
            assert 0 < remaining <= 30
            delta = remaining + 1
        return response

    monkeypatch.setattr(campaign_transport, "monotonic", lambda: real_clock() + delta)
    runtime.transport._wire = late
    status, body = http(create_app(config, hosted=runtime), config, "/v1/query", demo_body(runtime))
    assert status == 504
    assert body["error"]["code"] == "deadline_exceeded"


def test_ledger_reservation_round_order_and_exclusivity(runtime):
    runtime, _ = runtime
    ledger = runtime.transport.ledger
    with pytest.raises(CampaignFailure):
        ledger.start_round("holdout", "baseline")
    ledger.start_round("development", "baseline")
    ledger.claim("complete:development:baseline")
    ledger.start_round("development", "corrective")
    with pytest.raises(CampaignFailure):
        ledger.start_round("holdout", "baseline")
    ledger.claim("complete:development:corrective")
    ledger.start_round("holdout", "baseline")
    with pytest.raises(CampaignFailure):
        ledger.start_round("development", "corrective")
    other = UsageLedger(ledger.path, runtime.campaign, create=False)
    with ledger.exclusive(), pytest.raises(CampaignFailure), other.exclusive():
        pass
    assert ledger.reserve("query_embeddings", 256, 38_400) == 1
    assert other.report()[0]["outcome"] == "unknown"
    with pytest.raises(CampaignFailure):
        other.reserve("query_embeddings", ledger.budget["reserved_tokens"], 0)
    assert len(other.report()) == 1


def test_live_environment_is_closed_before_reading_credential(runtime, monkeypatch):
    _, config = runtime
    environ = campaign_module.os.environ

    class Environment:
        def get(self, key, default=None):
            assert key != "GEMINI_API_KEY"
            return environ.get(key, default)

    with monkeypatch.context() as changes:
        changes.setattr(campaign_module, "os", SimpleNamespace(environ=Environment()))
        changes.setattr(campaign_module, "LIVE_ALLOWANCE", None)
        with pytest.raises(ValueError, match="campaign authorization"):
            create_app(config)


def test_early_holdout_cannot_claim_index_or_dispatch(runtime, monkeypatch):
    runtime, config = runtime
    ledger = runtime.transport.ledger

    def unexpected_wire(*args):
        pytest.fail("An ineligible round dispatched to the provider")

    monkeypatch.setattr(runtime.transport, "_wire", unexpected_wire)
    with StringIO() as report, ledger.operation(), pytest.raises(CampaignFailure):
        evaluate(runtime, config.database, "holdout", "baseline", report, mock=True)

    assert not config.database.exists()
    assert ledger.report() == []
    ledger.claim("index")  # The rejected evaluator did not consume the only index slot.


def test_local_index_error_leaves_an_eligible_round_available(runtime):
    runtime, config = runtime
    ledger = runtime.transport.ledger
    with VectorStore(config.database) as store:
        store.publish(runtime.campaign.root / "corpus", expected_generation=0)

    with StringIO() as report, ledger.operation():
        with pytest.raises(ValueError, match="fresh or compatible database"):
            evaluate(runtime, config.database, "development", "baseline", report, mock=True)
        ledger.require_eligible_round("development", "baseline")

    assert ledger.report() == []


def test_ledger_keeps_attempts_and_completed_rounds_across_quota_windows(runtime, monkeypatch):
    runtime, _ = runtime
    ledger = runtime.transport.ledger
    monkeypatch.setattr(campaign_transport, "time", lambda: 1000)
    ledger.start_round("development", "baseline")
    attempt = ledger.reserve("query_embeddings", 256, 38_400)
    ledger.claim("complete:development:baseline")

    monkeypatch.setattr(campaign_transport, "time", lambda: 1000 + 86_400)
    reopened = UsageLedger.open_approved(ledger.path, runtime.campaign, ledger.ledger_id)
    reopened.start_round("holdout", "baseline")
    with pytest.raises(CampaignFailure):
        reopened.start_round("development", "baseline")
    assert reopened.report()[0]["id"] == attempt
    assert reopened.reserve("query_embeddings", 256, 38_400) == attempt + 1


def test_attempt_spacing_uses_the_previous_persisted_reservation(runtime, monkeypatch):
    runtime, _ = runtime
    ledger = runtime.transport.ledger
    calls = []
    monkeypatch.setattr(campaign_transport, "time", lambda: 1000)
    ledger.reserve("query_embeddings", 256, 38_400)
    monkeypatch.setattr(campaign_transport, "time", lambda: 1001)
    monkeypatch.setattr(campaign_transport, "sleep", calls.append)
    reopened = UsageLedger.open_approved(ledger.path, runtime.campaign, ledger.ledger_id)
    reopened.pace(campaign_transport.monotonic() + 10, MIN_ATTEMPT_INTERVAL_SECONDS)
    assert calls == [5]


@pytest.mark.parametrize(
    "invalid", ["file-mode", "directory-mode", "owner", "identity", "manifest", "symlink"]
)
def test_live_activation_rejects_unapproved_ledger_before_reading_credential(
    runtime, monkeypatch, invalid
):
    runtime, _ = runtime
    ledger = runtime.transport.ledger
    campaign = runtime.campaign
    allowance = LiveAllowance(
        "synthetic-approval", campaign.manifest_hash, ledger.path, ledger.ledger_id
    )
    if invalid == "file-mode":
        ledger.path.chmod(0o640)
    elif invalid == "directory-mode":
        ledger.path.parent.chmod(0o750)
    elif invalid == "owner":
        monkeypatch.setattr(campaign_transport.os, "geteuid", lambda: ledger.path.stat().st_uid + 1)
    elif invalid == "identity":
        allowance = replace(allowance, ledger_id=uuid4().hex)
    elif invalid == "manifest":
        with closing(ledger.connect()) as db, db:
            db.execute("UPDATE campaign SET manifest = ?", ("other manifest",))
    elif invalid == "symlink":
        alias = ledger.path.with_name("alias.db")
        alias.symlink_to(ledger.path)
        allowance = replace(allowance, ledger_path=alias)
    monkeypatch.setattr(campaign_module, "LIVE_ALLOWANCE", allowance)

    environ = campaign_module.os.environ

    class Environment:
        def get(self, key, default=None):
            assert key != "GEMINI_API_KEY"
            return environ.get(key, default)

    monkeypatch.setattr(campaign_module, "os", SimpleNamespace(environ=Environment()))
    with pytest.raises((ValueError, CampaignFailure)):
        HostedRuntime.from_env()


def test_open_approved_ledger_rejects_file_replacement(runtime):
    runtime, _ = runtime
    ledger = runtime.transport.ledger
    opened = UsageLedger.open_approved(ledger.path, runtime.campaign, ledger.ledger_id)
    ledger.path.rename(ledger.path.with_name("retired.db"))
    UsageLedger(ledger.path, runtime.campaign)
    with pytest.raises(ValueError, match="replaced"):
        opened.report()
    with pytest.raises(ValueError, match="identity mismatch"):
        UsageLedger.open_approved(ledger.path, runtime.campaign, ledger.ledger_id)


def test_scoring_does_not_count_runtime_failure_as_abstention():
    rows = [
        {
            "stage": "curated",
            "case": str(uuid4()),
            "answerable": False,
            "elapsed_ms": 0,
            "error": "timeout",
        },
    ]
    metrics = score(rows, {})["curated"]
    assert metrics["abstention_recall"] == {"n": 0, "N": 1, "value": 0}
    assert metrics["citation_integrity"]["value"] is None


@pytest.mark.parametrize(
    ("case_id", "claim_count", "reason"),
    [
        ("reed-handoff", 2, None),
        ("reed-changed-procedure", 1, None),
        ("reed-missing-fact", 0, "insufficient_evidence"),
        ("reed-conflicting", 0, "conflicting_evidence"),
    ],
)
def test_recovery_instruction_accepts_exact_development_outputs(
    runtime, case_id, claim_count, reason
):
    from eka.evaluate_hosted import evaluate_case
    from eka.hosted import RECOVERY_INSTRUCTION, GeminiGeneration

    runtime, config = runtime
    runtime.index(config.database)
    runtime.generation = GeminiGeneration(runtime.transport, runtime.campaign, RECOVERY_INSTRUCTION)
    row = next(row for row in runtime.campaign.cases["development"] if row["id"] == case_id)

    def wire(url, encoded, deadline):
        status, raw = mock_wire(url, encoded, deadline)
        if not url.endswith(":generateContent"):
            return status, raw
        request = json.loads(encoded)
        assert request["systemInstruction"]["parts"][0]["text"] == RECOVERY_INSTRUCTION
        context = json.loads(request["contents"][0]["parts"][0]["text"])
        assert context["firmware"] == row["firmware"]
        reply = json.loads(raw)
        part = reply["candidates"][0]["content"]["parts"][0]
        part["text"] = json.dumps(
            {
                "claims": [
                    {"text": source["excerpt"], "evidence_ids": [source["evidence_id"]]}
                    for source in context["evidence"][:claim_count]
                ],
                "abstention_reason": reason,
            }
        )
        return status, json.dumps(reply).encode()

    runtime.transport._wire = wire
    result, _ = evaluate_case(runtime, config.database, row, "curated", None)
    assert result["status"] == ("answered" if claim_count else "abstained")
    assert result["abstention_reason"] == reason
    assert result["citations_valid"] == result["citations_total"] == claim_count
    assert runtime.transport.ledger.report()[-1]["diagnostic"]["validation_stage"] == "passed"


@pytest.mark.parametrize(
    ("failure", "stage", "status", "finish", "outcome"),
    [
        ("non_json", "response_json", 200, None, "protocol"),
        ("truncated", "finish_reason", 200, "MAX_TOKENS", "protocol"),
        ("bad_draft", "draft_json", 200, None, "protocol"),
        ("paraphrase", "excerpt_mismatch", 200, None, "ok"),
        ("unavailable", "http_status", 503, None, "unavailable"),
    ],
)
def test_campaign_records_redacted_generation_diagnostics(
    runtime, failure, stage, status, finish, outcome
):
    from eka.evaluate_hosted import evaluate_case

    runtime, config = runtime
    runtime.index(config.database)
    row = runtime.campaign.cases["development"][0]
    sentinel = "synthetic diagnostic content must never enter the ledger"

    def wire(url, encoded, deadline):
        code, raw = mock_wire(url, encoded, deadline)
        if not url.endswith(":generateContent"):
            return code, raw
        if failure == "unavailable":
            return 503, sentinel.encode()
        if failure == "non_json":
            return 200, sentinel.encode()
        reply = json.loads(raw)
        candidate = reply["candidates"][0]
        part = candidate["content"]["parts"][0]
        if failure == "truncated":
            candidate["finishReason"] = "MAX_TOKENS"
        elif failure == "bad_draft":
            part["text"] = sentinel
        else:
            draft = json.loads(part["text"])
            draft["claims"][0]["text"] = sentinel
            part["text"] = json.dumps(draft)
        return code, json.dumps(reply).encode()

    runtime.transport._wire = wire
    result, _ = evaluate_case(runtime, config.database, row, "curated", None)
    attempts = runtime.transport.ledger.report()
    assert attempts[-1]["outcome"] == outcome
    assert attempts[-1]["diagnostic"] == {
        "validation_stage": stage,
        "http_status": status,
        "finish": finish,
    }
    assert sentinel not in json.dumps(attempts)
    if failure == "paraphrase":
        assert result["abstention_reason"] == "unverified_grounding"
        assert result["claims"] == []
