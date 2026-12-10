import json
import secrets
from dataclasses import replace
from uuid import uuid4

import pytest
from test_api import exchange

from eka import api, campaign_transport
from eka.api import DemoConfig, create_app
from eka.campaign import Campaign, HostedRuntime
from eka.campaign_transport import CampaignTransport, UsageLedger
from eka.egress import CampaignFailure
from eka.evaluate_hosted import check, mock_wire, score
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
    environ = api.os.environ

    class Environment:
        def get(self, key, default=None):
            assert key != "GEMINI_API_KEY"
            return environ.get(key, default)

    with monkeypatch.context() as changes:
        changes.setattr(api.os, "environ", Environment())
        with pytest.raises(ValueError, match="campaign authorization"):
            create_app(config)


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
