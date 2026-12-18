"""Offline API verification for the first paid Vertex version reaching the decoder."""

from contextlib import closing
from pathlib import Path
from time import sleep
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from scripts.check_paid_framework import DNS, ORIGIN, WIX, Scenario, browser
from src.eka.framework_pipeline import frame_json
from src.eka.framework_profiles import HOSTED_SHA256
from src.eka.framework_recording import _request
from src.eka.framework_recovery import _require_isolation
from src.eka.framework_vertex import PaidVertexWire, VertexScope
from src.eka.knowledge import ROUTINE


@pytest.mark.parametrize(
    ("pinned", "later_version"),
    [(None, ROUTINE), (ROUTINE, ROUTINE), (None, ROUTINE + "-unexpected")],
)
def test_vertex_reply_reaches_browser_and_bearer(tmp_path, monkeypatch, pinned, later_version):
    assets = Path("/Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var")
    if not all((assets / name).is_dir() for name in ("corrective-r3", "corrective-hosted")):
        pytest.skip("The locked customer test assets are unavailable")
    try:
        _require_isolation()
    except ValueError:
        pytest.skip("Run this application test in the credential-free loopback namespace")
    scenario = Scenario(
        tmp_path,
        "vertex-decoder",
        [("browser", WIX, DNS), ("bearer", WIX, DNS)],
    )
    scope = VertexScope.model_construct(
        **{
            **scenario.scope.model_dump(),
            "model_version": pinned,
            "project": "synthetic-project",
            "prompts": scenario.scope.prompts,
        },
        provider="vertex-ai",
        generation_location="us",
        embedding_location="us-central1",
    )
    monkeypatch.setattr("src.eka.framework_vertex.credential_handle", lambda _scope: None)
    monkeypatch.setattr(
        PaidVertexWire, "index_binding", lambda self: ("customer-demo-r1", HOSTED_SHA256)
    )
    monkeypatch.setattr(PaidVertexWire, "disclosure", scenario.scope.approval)
    observed = ROUTINE

    def response(url, encoded, deadline, dispatch):
        flight = _request.get()
        if flight.stage == "embedding":
            body = {
                "predictions": [
                    {
                        "embeddings": {
                            "values": [1.0] + [0.0] * 767,
                            "statistics": {"token_count": 8, "truncated": False},
                        }
                    }
                ]
            }
        else:
            assert flight.support_options
            draft = {"outcome": "partial", "message": "", "claims": [{"support": 1}]}
            body = {
                "modelVersion": observed,
                "usageMetadata": {
                    "promptTokenCount": 100,
                    "candidatesTokenCount": 20,
                    "totalTokenCount": 120,
                },
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": frame_json(draft)}]}}
                ],
            }
        return dispatch(lambda: SimpleNamespace(finish=lambda: (200, frame_json(body))))

    def start_worker():
        scenario.paid_wire = PaidVertexWire(
            scope,
            scenario.path,
            scenario.scope_digest,
            scenario.usage,
            response,
            verified_indexes=HOSTED_SHA256,
        )
        return scenario.app(assets / "corrective-r3", assets / "corrective-hosted")

    with (
        start_worker() as (app, token),
        TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 59001)) as client,
    ):
        headers = browser(WIX, scenario.processing)
        assert (
            client.post("/demo/access", headers={**headers, "X-EKA-Access": token}).status_code
            == 200
        )
        assert client.post("/demo/consent?grant=true", headers=headers).status_code == 200
        reply = client.post("/demo/query", headers=headers, json={"question": DNS})
        assert reply.status_code == 200
        first = reply.json()
        assert first["status"] == "answered"
        citation = first["evidence"][0]
        assert (
            client.get(f"/demo/evidence/{citation['evidence_id']}", headers=headers).status_code
            == 200
        )

    with closing(scenario.usage.connect()) as db:
        assert db.execute(
            "SELECT version, outcome FROM development_attempt WHERE method='generateContent'"
        ).fetchall() == [(ROUTINE, "ok")]

    # The default synthetic generation quota spaces starts four seconds apart.
    sleep(4)
    observed = later_version
    scenario.paid_wire = PaidVertexWire(
        scope,
        scenario.path,
        scenario.scope_digest,
        scenario.usage,
        response,
        verified_indexes=HOSTED_SHA256,
    )
    with (
        scenario.app(
            assets / "corrective-r3", assets / "corrective-hosted", surface="bearer", profile=WIX
        ) as (app, token),
        TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 59001)) as client,
    ):
        reply = client.post(
            "/v1/query", headers={"Authorization": f"Bearer {token}"}, json={"question": DNS}
        )
        if later_version == ROUTINE:
            assert reply.status_code == 200
            assert reply.json()["status"] == "answered"
        else:
            assert reply.status_code == 502
    with closing(scenario.usage.connect()) as db:
        assert db.execute(
            "SELECT version, outcome FROM development_attempt WHERE method='generateContent' ORDER BY id"
        ).fetchall() == [
            (ROUTINE, "ok"),
            (ROUTINE, "ok") if later_version == ROUTINE else (None, "protocol"),
        ]
