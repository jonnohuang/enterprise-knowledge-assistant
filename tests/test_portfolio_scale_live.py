"""Exercise future campaign activation through real application boundaries with a recording wire."""

import json
from contextlib import closing
from pathlib import Path
from secrets import token_urlsafe
from types import SimpleNamespace

import pytest
from test_api import exchange
from test_portfolio_r2 import IndexEmbedding

from eka import development, portfolio_r2, portfolio_scale_live
from eka import development_spend as spend
from eka.api import DemoConfig, create_app
from eka.egress import CampaignFailure
from eka.hosted import GENERATION_MODEL
from eka.portfolio_demo import CORPUS
from eka.portfolio_hosted import PRINCIPAL, PROFILE
from eka.portfolio_scale import build_release
from eka.portfolio_scale_live import DISCLOSURE, LiveCatalog, PortfolioScaleRuntime, ScaleAllowance

WIX = "Which provider controls the DNS with Wix name servers versus pointing?"
IBM = "Where are the log settings stored for IBM Atlas Extensions 6.0.3.3?"
UNSUPPORTED = "Does Wix DNS pointing guarantee a five-minute domain transfer?"
QUESTIONS = {WIX: ("wix-nameservers", "wix-pointing"), IBM: ("tech-atlas-logging",)}


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    now = spend.END + 60
    for module in (development, portfolio_r2, portfolio_scale_live):
        monkeypatch.setattr(module, "time", lambda: now)
    monkeypatch.setattr(development, "SAMPLE_INTERVAL_SECONDS", 0)
    usage = development.DevelopmentUsage(tmp_path / "ledger", sample_daily_limit=60)
    with closing(usage.connect()) as db, db:
        db.execute("INSERT INTO development_spending_window VALUES(1,?)", (spend.WINDOW,))
        db.execute(
            "INSERT INTO development_billed_output_limit VALUES(?,65536)", (GENERATION_MODEL,)
        )
    manifest = json.loads(Path("data/portfolio-scale/seed-review.json").read_text())
    for row in manifest["records"]:
        row["provider_review"] = "Mock approved public note for recording test"
    review, release = tmp_path / "review.json", tmp_path / "release"
    review.write_text(json.dumps(manifest))
    build_release(review, CORPUS, release)
    catalog = LiveCatalog(release)
    vectors = IndexEmbedding(catalog.inputs).vectors
    by_text = {item.text: item for item in catalog.inputs}
    by_doc = {catalog.chunk_documents[item.chunk_id]: item for item in catalog.inputs}
    calls = []

    def wire(url, raw, _deadline):
        payload = json.loads(raw)
        if url.endswith(":embedContent"):
            text = payload["content"]["parts"][0]["text"]
            calls.append(payload["taskType"])
            item = (
                by_text[text]
                if payload["taskType"] == "RETRIEVAL_DOCUMENT"
                else by_doc[QUESTIONS.get(text, ("wix-nameservers",))[0]]
            )
            return 200, json.dumps(
                {
                    "embedding": {"values": vectors[item.chunk_id]},
                    "usageMetadata": {"promptTokenCount": 50},
                }
            )
        calls.append("generation")
        data = json.loads(payload["contents"][0]["parts"][0]["text"])
        matched = {
            catalog.chunk_documents[by_text[source["excerpt"]].chunk_id]: source["evidence_id"]
            for source in data["evidence"]
        }
        ids = [matched[key] for key in QUESTIONS.get(data["question"], ())]
        draft = {"evidence_ids": ids, "abstention_reason": None if ids else "insufficient_evidence"}
        return 200, json.dumps(
            {
                "modelVersion": GENERATION_MODEL,
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(draft)}]}}
                ],
                "usageMetadata": {
                    "promptTokenCount": 100,
                    "candidatesTokenCount": 40,
                    "totalTokenCount": 140,
                },
            }
        )

    budget = spend.CampaignBudget(
        "mock-scale", now - 1, now + 1000, 10**10, 300, 500, 3000, "mock tariff"
    )
    grant = ScaleAllowance(
        "named reviewer",
        "a" * 40,
        catalog.packet_sha256,
        budget,
        indexing_attempts=25,
        engineering_attempts=8,
        owner_attempts=30,
        owner_floor=10**9,
    )

    def runtime(phase):
        return PortfolioScaleRuntime(
            development.DevelopmentTransport(
                usage, wire, GENERATION_MODEL, embedding_profile=PROFILE
            ),
            catalog,
            grant,
            phase,
        )

    return SimpleNamespace(
        catalog=catalog, calls=calls, database=release / "live.db", runtime=runtime, usage=usage
    )


def test_private_campaign_runs_with_indexing_allowance_and_protected_owner_attempts(scenario):
    indexer = scenario.runtime("indexing")
    with pytest.raises(CampaignFailure):
        indexer.build_index(scenario.database)
    assert scenario.calls == []
    indexer.register()
    indexer.build_index(scenario.database)
    assert scenario.calls == ["RETRIEVAL_DOCUMENT"] * len(scenario.catalog.inputs)
    with closing(scenario.usage.connect()) as db:
        before = db.execute("SELECT count(*) FROM development_spend").fetchone()
    saved = scenario.database.with_name("reused.db")
    indexer.build_index(saved, reuse=scenario.database)
    assert scenario.calls == ["RETRIEVAL_DOCUMENT"] * len(scenario.catalog.inputs)
    recovered = scenario.database.with_name("recovered-from-private-cache.db")
    indexer.build_index(recovered)
    assert scenario.calls == ["RETRIEVAL_DOCUMENT"] * len(scenario.catalog.inputs)
    assert scenario.runtime("owner").usage_summary()["remaining"] == 30

    hosted = scenario.runtime("engineering")
    token = token_urlsafe(32)
    config = DemoConfig("test", saved, PRINCIPAL, token, provider="gemini-portfolio-scale")
    app = create_app(config, hosted=hosted)
    assert exchange(app, "/readyz")[0] == 200
    assert exchange(app, "/demo/profile")[0] == 200
    headers = {
        "x-eka-access": token,
        "x-eka-inference-consent": DISCLOSURE,
        "x-eka-demo": "browser",
        "origin": "http://localhost:8000",
        "content-type": "application/json",
    }

    def ask(question, access=None):
        return exchange(
            app,
            "/demo/query",
            method="POST",
            headers=access,
            chunks=[json.dumps({"question": question}).encode()],
        )

    assert (
        ask(WIX, {key: value for key, value in headers.items() if key != "x-eka-access"})[0] == 401
    )
    for question in ("Wix DNS. Patient identifier: ZZ-119084", "What is the capital of France?"):
        status, _, raw = ask(question, headers)
        assert (status, json.loads(raw)["error"]["code"]) == (
            403,
            "unsafe_input" if "Patient" in question else "outside_scope",
        )
    with closing(scenario.usage.connect()) as db:
        assert db.execute("SELECT count(*) FROM development_spend").fetchone() == before

    for question, expected in QUESTIONS.items():
        status, _, raw = ask(question, headers)
        body = json.loads(raw)
        assert (status, body.get("status")) == (200, "answered"), body.get("error")
        assert {row["document_id"] for row in body["evidence"]} == set(expected)
        for row in body["evidence"]:
            status, _, raw = exchange(app, "/demo/evidence/" + row["evidence_id"], headers=headers)
            citation = json.loads(raw)
            assert status == 200
            assert (
                citation.pop("original_source")
                == scenario.catalog.by_id[row["document_id"]]["source_url"]
            )
            assert citation == row
    assert hosted.usage_summary()["remaining"] == 4
    status, _, raw = ask(UNSUPPORTED, headers)
    assert (status, json.loads(raw)["status"]) == (200, "abstained")
    assert hosted.usage_summary()["remaining"] == 2
    assert scenario.runtime("owner").usage_summary()["remaining"] == 30
    hosted.revoke()
    assert ask(WIX, headers)[0] == 403


def test_scale_startup_has_no_implicit_grant_and_declines_mixed_eligibility(tmp_path, monkeypatch):
    monkeypatch.setattr(portfolio_scale_live, "SCALE_ALLOWANCE", None)
    review = Path("data/portfolio-scale/seed-review.json")
    with pytest.raises(ValueError, match="separate exact"):
        PortfolioScaleRuntime.from_env()
    value = json.loads(review.read_text())
    value["records"][0]["provider_review"] = "Only one mock approved document"
    document = tmp_path / "review.json"
    document.write_text(json.dumps(value))
    build_release(document, CORPUS, tmp_path / "mixed")
    with pytest.raises(ValueError, match="wholly approved"):
        LiveCatalog(tmp_path / "mixed")
