import json
from datetime import datetime
from pathlib import Path
from secrets import token_urlsafe
from types import SimpleNamespace

import pytest
from test_api import exchange
from test_hosted_campaign import http

from eka import development, development_spend, portfolio_hosted
from eka.api import DemoConfig, create_app
from eka.egress import CampaignFailure
from eka.gemini_http import _ENDPOINT, _request_payload
from eka.hosted import GENERATION_MODEL, EmbeddingRequest
from eka.ingest import digest
from eka.portfolio_hosted import PRINCIPAL, PROFILE, PortfolioCatalog, PortfolioRuntime
from eka.retrieval import VectorStore


@pytest.fixture
def sources(tmp_path):
    root = tmp_path / "sources"
    root.mkdir()
    entries = []
    allowed = {}
    for doc_id, text, access in (
        ("sleeve", "The paper sleeve is labeled Sky Blue.", {"scope": "tenant"}),
        ("tray", "Use tray three to load the Sky Blue sleeve.", {"scope": "tenant"}),
        ("dial", "The calibration dial should be set to seven.", {"scope": "tenant"}),
        (
            "internal",
            "The internal calibration review queue is Birch.",
            {"scope": "groups", "groups": ["network-oncall"]},
        ),
    ):
        entry = {
            "tenant_id": "harbor-lab",
            "document_id": doc_id,
            "path": f"{doc_id}.md",
            "title": doc_id,
            "source_label": "Synthetic test source",
            "firmware": [],
            "visibility": access,
            "state": "active",
        }
        markdown = f"# {doc_id}\n\n{text}\n"
        (root / entry["path"]).write_text(markdown)
        entries.append(entry)
        if access["scope"] == "tenant":
            allowed[doc_id] = digest([entry, markdown])
    (root / "manifest.json").write_text(json.dumps({"revision": "test", "documents": entries}))
    (root / "guide.json").write_text(
        json.dumps(
            [
                {"id": "packing", "description": "Pack the sleeve", "questions": []},
                {"id": "calibration", "description": "Calibrate the press", "questions": []},
            ]
        )
    )
    (root / "hosted-packet.json").write_text(
        json.dumps(
            {
                "documents": allowed,
                "scenarios": {
                    "packing": [
                        {
                            "id": "pack",
                            "question": "What color is the sleeve and where do I load it?",
                            "label": "Pack the sleeve",
                            "kind": "Two sources",
                        }
                    ],
                    "calibration": [
                        {
                            "id": "calibrate",
                            "question": "Where should I set the calibration dial?",
                            "label": "Set the dial",
                            "kind": "",
                        },
                        {
                            "id": "warranty",
                            "question": "How long is the press warranty?",
                            "label": "Check warranty",
                            "kind": "Missing evidence",
                        },
                    ],
                },
            }
        )
    )
    return root


def test_unapproved_customer_runtime_stops_before_opening_transport(tmp_path, monkeypatch):
    monkeypatch.setattr(portfolio_hosted, "LIVE_ALLOWANCE", None)
    monkeypatch.setattr(
        development.DevelopmentTransport, "from_env", lambda **_: pytest.fail("opened transport")
    )
    config = DemoConfig(
        "test", tmp_path / "index.db", PRINCIPAL, token_urlsafe(), provider="gemini-portfolio"
    )
    with pytest.raises(ValueError, match="exact egress authorization"):
        create_app(config)
    assert not config.database.exists()


def test_published_customer_allowance_expires_before_any_extended_paid_window(monkeypatch):
    expiry = datetime.fromisoformat("2026-12-12T14:00:00-08:00").timestamp()
    monkeypatch.setattr(portfolio_hosted, "time", lambda: expiry)
    monkeypatch.setattr(development_spend, "END", expiry + 86400)
    monkeypatch.setattr(
        development.DevelopmentTransport, "from_env", lambda **_: pytest.fail("opened transport")
    )
    with pytest.raises(CampaignFailure) as denied:
        PortfolioRuntime.from_env()
    assert denied.value.reason == "spend_expired"


def test_source_changes_and_group_documents_fail_packet_verification(sources):
    assert len(PortfolioCatalog(sources).documents) == 3
    file = sources / "tray.md"
    original = file.read_text()
    file.write_text(original.replace("three", "four"))
    with pytest.raises(ValueError, match="source drift"):
        PortfolioCatalog(sources)
    file.write_text(original)
    packet_path = sources / "hosted-packet.json"
    packet = json.loads(packet_path.read_text())
    manifest = json.loads((sources / "manifest.json").read_text())
    private = next(row for row in manifest["documents"] if row["document_id"] == "internal")
    packet["documents"]["internal"] = digest([private, (sources / private["path"]).read_text()])
    packet_path.write_text(json.dumps(packet))
    with pytest.raises(ValueError, match="source drift"):
        PortfolioCatalog(sources)


def test_portfolio_wire_uses_exact_questions_and_reserves_paid_attempts(
    sources, tmp_path, monkeypatch
):
    now = development_spend.START + 60
    monkeypatch.setattr(development, "time", lambda: now)
    monkeypatch.setattr(portfolio_hosted, "time", lambda: now)
    monkeypatch.setattr(development, "SAMPLE_INTERVAL_SECONDS", 0)
    usage = development.DevelopmentUsage(tmp_path / "ledger", sample_daily_limit=60)
    with usage.connect() as db:
        db.execute(
            "INSERT INTO development_spending_window VALUES (1,?)", (development_spend.WINDOW,)
        )
        db.execute(
            "INSERT INTO development_billed_output_limit VALUES (?,?)", (GENERATION_MODEL, 512)
        )
    calls = []
    catalog = PortfolioCatalog(sources)
    pack, dial, warranty = [case["question"] for case in catalog.cases["development"]]

    def wire(url, encoded, deadline):
        payload = json.loads(encoded)
        calls.append((url.rsplit("/", 1)[-1], payload))
        if url.endswith(":embedContent"):
            return 200, json.dumps(
                {
                    "embedding": {"values": [1.0] * PROFILE.dimension},
                    "usageMetadata": {"promptTokenCount": 10},
                }
            ).encode()
        request = json.loads(payload["contents"][0]["parts"][0]["text"])
        sources_by_text = {e["excerpt"]: e["evidence_id"] for e in request["evidence"]}
        question = request["question"]
        if question == pack:
            ids = [key for text, key in sources_by_text.items() if "sleeve" in text]
        elif question == dial:
            ids = [key for text, key in sources_by_text.items() if "dial" in text]
        else:
            assert question == warranty
            ids = []
        draft = {"evidence_ids": ids, "abstention_reason": None if ids else "insufficient_evidence"}
        return 200, json.dumps(
            {
                "modelVersion": GENERATION_MODEL,
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": json.dumps(draft)}]},
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 200,
                    "candidatesTokenCount": 20,
                    "totalTokenCount": 220,
                },
            }
        ).encode()

    transport = development.DevelopmentTransport(
        usage,
        wire,
        GENERATION_MODEL,
        embedding_profile=PROFILE,
        allow_document_embeddings=True,
        require_paid=True,
        validate_dispatch=catalog.validate_dispatch,
    )
    runtime = PortfolioRuntime(transport, catalog, now + 300)
    database = tmp_path / "index.db"
    first = runtime.prepare(database)
    assert runtime.prepare(database) == first
    assert len(calls) == 3
    assert all(task == f"{PROFILE.name}:embedContent" for task, _ in calls)
    assert all("internal" not in str(payload) for _, payload in calls)

    config = DemoConfig(
        "test",
        database,
        PRINCIPAL,
        token_urlsafe(),
        provider="gemini-portfolio",
        browser_sessions=True,
    )
    app = create_app(config, hosted=runtime)
    assert http(app, config, "/readyz")[0] == 200
    assert http(app, config, "/demo/profile", authorized=False) == (
        200,
        {
            "mode": "hosted",
            "generation": GENERATION_MODEL,
            "generation_provider": "Gemini Developer API",
            "embedding": PROFILE.name,
            "embedding_provider": "Gemini Developer API",
            "dimensions": PROFILE.dimension,
            "store": "SQLite",
        },
    )
    assert http(app, config, "/v1/query", {"question": pack + " Please."})[0] == 403
    assert http(app, config, "/v1/query", {"question": pack, "firmware": "17"})[0] == 403
    assert len(calls) == 3
    browser = {"X-EKA-Demo": "browser", "Origin": "http://localhost:8000"}
    status, headers, _ = exchange(app, "/demo/session", method="POST", headers=browser)
    assert status == 200
    browser["Cookie"] = headers[b"set-cookie"].decode().split(";")[0]
    assert (
        exchange(app, "/demo/session?role=aster-escalation", method="POST", headers=browser)[0]
        == 403
    )
    _, _, raw = exchange(
        app,
        "/demo/query",
        method="POST",
        headers={**browser, "Content-Type": "application/json"},
        chunks=[json.dumps({"question": pack}).encode()],
    )
    response = json.loads(raw)
    assert response["status"] == "answered"
    assert {e["document_id"] for e in response["evidence"]} == {"sleeve", "tray"}
    for item in response["evidence"]:
        assert http(app, config, item["url"]) == (200, item)
    assert http(app, config, "/v1/query", {"question": dial})[1]["status"] == "answered"
    assert http(app, config, "/v1/query", {"question": warranty})[1]["status"] == "abstained"
    assert [task for task, _ in calls[3:]] == [
        f"{PROFILE.name}:embedContent",
        f"{GENERATION_MODEL}:generateContent",
    ] * 3
    with usage.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM development_spend").fetchone() == (9,)
        assert db.execute(
            "SELECT COUNT(*) FROM development_spend WHERE reported_input=10 AND reported_output=0"
        ).fetchone() == (6,)
        first_hold = db.execute(
            "SELECT accounted FROM development_spend WHERE attempt_id=1"
        ).fetchone()[0]
        db.execute(
            "UPDATE development_spend SET accounted=? WHERE attempt_id=1",
            (development_spend.CAP_NANO_USD,),
        )
    assert http(app, config, "/v1/query", {"question": dial})[0] == 503
    assert len(calls) == 9
    with usage.connect() as db:
        db.execute("UPDATE development_spend SET accounted=? WHERE attempt_id=1", (first_hold,))
        db.execute("DELETE FROM development_spending_window")
    assert http(app, config, "/v1/query", {"question": dial})[0] == 503
    assert len(calls) == 9
    with pytest.raises(CampaignFailure, match="Hosted campaign request failed"):
        runtime.expires_at = now
        runtime.prepare(Path(tmp_path / "expired.db"))
    assert not (tmp_path / "expired.db").exists()
    with VectorStore(database) as store:
        store.delete("harbor-lab", "tray", expected_generation=store.generation)
    for evidence_item in response["evidence"]:
        assert http(app, config, evidence_item["url"])[0] == 404
    assert len(calls) == 9


def test_portfolio_forwarding_accepts_only_scoped_sandbox_gateway(tmp_path, monkeypatch):
    from eka import api

    config = DemoConfig(
        "test", tmp_path / "index.db", PRINCIPAL, token_urlsafe(), provider="gemini-portfolio"
    )
    gateway = "172.17.0.1"
    monkeypatch.setenv("SANDBOX_NAME", "unrelated")
    monkeypatch.setattr(api, "sandbox_forward_peer", lambda: gateway)
    with pytest.raises(ValueError, match="exact eka-dev gateway"):
        create_app(config, forward_peer=gateway)
    monkeypatch.setenv("SANDBOX_NAME", "eka-dev")
    with pytest.raises(ValueError, match="exact eka-dev gateway"):
        create_app(config, forward_peer="172.17.0.2")

    # Health has no credential or provider dependency. The real HTTP middleware
    # checks both the admitted peer and the localhost Host on every request.
    hosted = SimpleNamespace(embedding=None, generation=None)
    app = create_app(config, hosted=hosted, forward_peer=gateway)
    assert exchange(app, "/healthz", peer=gateway)[0] == 200
    assert exchange(app, "/healthz", peer="172.17.0.2")[0] == 403
    assert exchange(app, "/healthz", peer=gateway, host="192.0.2.2")[0] == 403


def test_dispatch_rejects_modified_payload_and_destination(sources):
    catalog = PortfolioCatalog(sources)
    text = next(iter(catalog.documents)).text
    request = EmbeddingRequest(PROFILE.name, "RETRIEVAL_DOCUMENT", PROFILE.dimension, (text,))
    method, payload = _request_payload(request, embedding_profile=PROFILE)
    exact = json.dumps(payload, separators=(",", ":"))
    url = f"{_ENDPOINT}/models/{PROFILE.name}:{method}"
    catalog.validate_dispatch(request, url, exact)
    with pytest.raises(CampaignFailure) as destination:
        catalog.validate_dispatch(request, "https://example.invalid/embed", exact)
    assert destination.value.reason == "security"
    modified = json.dumps({**payload, "outputDimensionality": 1}, separators=(",", ":"))
    with pytest.raises(CampaignFailure) as body:
        catalog.validate_dispatch(request, url, modified)
    assert body.value.reason == "security"
