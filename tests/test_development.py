import json
import secrets
from contextlib import closing
from dataclasses import replace
from time import monotonic

import pytest
from test_hosted_campaign import http

from eka import development, evaluate_development
from eka.api import DemoConfig, create_app
from eka.campaign import Campaign, HostedRuntime
from eka.campaign_transport import CampaignTransport, UsageLedger
from eka.development import MODELS, DevelopmentRuntime, DevelopmentTransport, DevelopmentUsage
from eka.egress import CampaignFailure, dispatch_guard
from eka.evaluate_hosted import mock_wire
from eka.hosted import EMBEDDING_PROFILE, GENERATION_MODEL, EmbeddingRequest, provider_deadline


def attempts(usage):
    with closing(usage.connect()) as db:
        return db.execute(
            "SELECT method, http_status, outcome FROM development_attempt ORDER BY id"
        ).fetchall()


def success(url, encoded, deadline):
    if url.endswith(":embedContent"):
        return mock_wire(url, encoded, deadline)
    payload = json.loads(encoded)
    data = json.loads(payload["contents"][0]["parts"][0]["text"])
    evidence_id = data["evidence"][0]["evidence_id"]
    ids = [] if "same job" in data["question"] else [evidence_id]
    reason = None if ids else "insufficient_evidence"
    return reply(url, ids, reason)


def reply(url, ids, reason=None):
    return 200, json.dumps(
        {
            "modelVersion": url.rsplit("/", 1)[1].split(":")[0],
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {"evidence_ids": ids, "abstention_reason": reason}
                                )
                            },
                        ]
                    },
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 500,
                "candidatesTokenCount": 70,
                "totalTokenCount": 570,
            },
        }
    ).encode()


@pytest.fixture(scope="module")
def completed_index(tmp_path_factory):
    root = tmp_path_factory.mktemp("mock-index")
    campaign = Campaign()
    ledger = UsageLedger(root / "historical.db", campaign)
    runtime = HostedRuntime(campaign, CampaignTransport(ledger, mock_wire, interval=0), live=True)
    index = root / "index.db"
    runtime.index(index)
    return index, campaign


@pytest.mark.parametrize("portfolio_retrieval", [None, "device"])
def test_normal_http_flow_uses_two_calls_and_authorized_excerpts(
    completed_index, tmp_path, portfolio_retrieval
):
    index, catalog = completed_index
    initial = index.read_bytes()
    usage = DevelopmentUsage(tmp_path)
    runtime = DevelopmentRuntime(
        DevelopmentTransport(usage, success, GENERATION_MODEL),
        catalog,
        portfolio_retrieval=portfolio_retrieval,
    )
    config = DemoConfig(
        "test", index, "aster-operator", secrets.token_urlsafe(), provider="gemini-development"
    )
    app = create_app(config, hosted=runtime)
    assert http(app, config, "/readyz")[0] == 200
    body = catalog.cases["development"][0]
    payload = {key: body[key] for key in ("question", "firmware")}
    assert http(app, config, "/v1/query", payload, authorized=False)[0] == 401
    assert http(app, config, "/v1/query", {**payload, "question": "Different question"})[0] == 403
    assert attempts(usage) == []

    status, result = http(app, config, "/v1/query", payload)
    assert status == 200 and result["status"] == "answered"
    (source,) = result["evidence"]
    assert result["claims"] == [
        {"text": source["excerpt"], "evidence_ids": [source["evidence_id"]]}
    ]
    assert http(app, config, source["url"]) == (200, source)
    foreign = replace(config, principal_id="partner-operator")
    assert http(create_app(foreign, hosted=runtime), foreign, source["url"])[0] == 404
    body = catalog.cases["development"][4]
    status, result = http(app, config, "/v1/query", {k: body[k] for k in ("question", "firmware")})
    assert status == 200 and result["status"] == "abstained"
    assert result["abstention_reason"] == "insufficient_evidence"
    assert result["claims"] == result["evidence"] == []
    assert attempts(usage) == [("embedContent", 200, "ok"), ("generateContent", 200, "ok")] * 2
    assert index.read_bytes() == initial


@pytest.mark.parametrize("ids", [["a" * 64], ["duplicate", "duplicate"]])
def test_selection_rejects_unapproved_or_repeated_ids(ids):
    from eka.generation import GenerationInput, SourceExcerpt

    data = GenerationInput("Question", None, (SourceExcerpt("duplicate", "Excerpt"),))
    with pytest.raises(ValueError):
        development.selection_draft({"evidence_ids": ids, "abstention_reason": None}, data)


def test_explicit_abstention_discards_selected_excerpts():
    from eka.generation import GenerationInput, SourceExcerpt

    data = GenerationInput("Question", None, (SourceExcerpt("known", "Excerpt"),))
    draft = development.selection_draft(
        {"evidence_ids": ["known"], "abstention_reason": "conflicting_evidence"}, data
    )
    assert draft == {"claims": [], "abstention_reason": "conflicting_evidence"}


@pytest.fixture
def embedding_scope():
    fenced = []
    guard = dispatch_guard.set(lambda: fenced.append(True))
    deadline = provider_deadline.set(monotonic() + 20)
    yield (
        EmbeddingRequest(EMBEDDING_PROFILE.name, "RETRIEVAL_QUERY", 768, ("Synthetic query",)),
        fenced,
    )
    provider_deadline.reset(deadline)
    dispatch_guard.reset(guard)


def test_transient_retries_and_persisted_circuit(tmp_path, embedding_scope, monkeypatch):
    request, fences = embedding_scope
    waits = []
    wall, start = development.time(), monotonic()
    monkeypatch.setattr(development, "uniform", lambda low, high: high)
    monkeypatch.setattr(development, "sleep", waits.append)
    monkeypatch.setattr(development, "time", lambda: wall + sum(waits))
    monkeypatch.setattr(development, "monotonic", lambda: start + sum(waits))
    usage = DevelopmentUsage(tmp_path)
    transport = DevelopmentTransport(usage, lambda *args: (503, b""), MODELS[0])
    with pytest.raises(CampaignFailure, match="Hosted") as stopped:
        transport(request, timeout_seconds=5)
    assert stopped.value.reason == "unavailable"
    assert waits == [1, 2]
    assert len(fences) == 3
    assert attempts(usage) == [("embedContent", 503, "unavailable")] * 3

    restarted = DevelopmentTransport(DevelopmentUsage(tmp_path), success, MODELS[0])
    with pytest.raises(CampaignFailure) as opened:
        restarted(request, timeout_seconds=5)
    assert opened.value.reason == "circuit_open"
    assert len(attempts(usage)) == 3


@pytest.mark.parametrize(("status", "reason"), [(401, "authentication"), (429, "quota")])
def test_permanent_provider_errors_are_not_retried(tmp_path, embedding_scope, status, reason):
    request, _ = embedding_scope
    usage = DevelopmentUsage(tmp_path)
    transport = DevelopmentTransport(usage, lambda *args: (status, b""), MODELS[0])
    with pytest.raises(CampaignFailure) as failure:
        transport(request, timeout_seconds=5)
    assert failure.value.reason == reason
    assert attempts(usage) == [("embedContent", status, reason)]


def test_usage_cap_and_parallel_rejection_survive_restart(tmp_path, embedding_scope):
    request, _ = embedding_scope
    usage = DevelopmentUsage(tmp_path, sample_daily_limit=1)
    transport = DevelopmentTransport(usage, success, MODELS[0])
    assert transport(request, timeout_seconds=5).status == 200
    restarted = DevelopmentTransport(
        DevelopmentUsage(tmp_path, sample_daily_limit=1), success, MODELS[0]
    )
    with usage.exclusive(), pytest.raises(CampaignFailure) as concurrent:
        restarted(request, timeout_seconds=5)
    assert concurrent.value.reason == "limit"
    with pytest.raises(CampaignFailure) as budget:
        restarted(request, timeout_seconds=5)
    assert budget.value.reason == "exhausted"
    assert attempts(usage) == [("embedContent", 200, "ok")]


def test_evaluation_resumes_without_repeating_successes(completed_index, tmp_path, monkeypatch):
    index, catalog = completed_index
    usage = DevelopmentUsage(tmp_path)
    runtime = DevelopmentRuntime(DevelopmentTransport(usage, success, MODELS[0]), catalog)
    visited = []
    first, second, *_ = evaluate_development.PILOT

    def run_case(_runtime, _db, row):
        case = row["id"]
        visited.append(case)
        return [{"error": "quota"}] if visited == [first, second] else [{"status": "answered"}]

    monkeypatch.setattr(evaluate_development, "_run_case", run_case)
    report_path = tmp_path / "pilot.json"
    report = evaluate_development.run(runtime, index, "pilot", report_path)
    assert list(report["cases"]) == [first, second]
    report = evaluate_development.run(runtime, index, "pilot", report_path)
    assert visited == [first, second, *evaluate_development.PILOT[1:]]
    assert len(report["cases"][second]) == 2
    with pytest.raises(ValueError, match="frozen"):
        evaluate_development.run(runtime, index, "holdout", tmp_path / "holdout.json")
