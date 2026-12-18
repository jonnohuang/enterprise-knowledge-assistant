"""Exercise the live-shaped B03 response boundary with network calls replaced."""

import json
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from scripts.check_paid_framework import ORIGIN, Scenario, browser
from scripts.prepare_vertex_owner_activation import PROMPTS
from src.eka.api import DemoConfig, create_app
from src.eka.corpus import _evidence_payload
from src.eka.framework_pipeline import RequestEvidence, frame_json, strict_json
from src.eka.framework_profiles import question_policy, shipping_verification
from src.eka.framework_recording import _request
from src.eka.framework_recovery import FrameworkRecovery, _require_isolation
from src.eka.framework_vertex import PaidVertexWire, VertexScope
from src.eka.framework_vertex_index import PROFILE, VertexIndexEmbedding
from src.eka.knowledge import ROUTINE
from src.eka.knowledge_anthropic import eligible
from src.eka.knowledge_grounding import (
    CUSTOMER_CLAIM_LENGTH,
    _plain,
    _source_units,
    customer_support_options,
    customer_wording,
)
from src.eka.knowledge_profiles import load_profiles
from src.eka.retrieval import VectorStore
from src.eka.sufficiency import terms

ASSETS = Path("/Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var")
INDEXES = ASSETS / "corrective-vertex-7832543330"
EXPECTED_MODEL = ROUTINE


def supported_units(excerpt, question):
    for quote in _source_units(excerpt):
        text = " ".join(_plain(quote).split())
        if (
            "parental" in quote.casefold()
            and terms(question) & terms(quote)
            and 16 <= len(quote) <= CUSTOMER_CLAIM_LENGTH
            and customer_wording(text, quote, excerpt)
        ):
            yield text, quote


@pytest.mark.parametrize(
    "reply_kind", ["usable", "unknown_support", "wrong_type", "max_tokens", "wix_guidance"]
)
def test_b03_live_shaped_reply_through_browser(tmp_path, monkeypatch, reply_kind):
    if not (INDEXES / "vertex-provenance.json").is_file():
        pytest.skip("The completed Vertex release is absent")
    try:
        _require_isolation()
    except ValueError:
        pytest.skip("Use the credential-free loopback namespace")

    _, profile_name, question = PROMPTS[1 if reply_kind == "wix_guidance" else 0]
    scenario = Scenario(tmp_path, "vertex-contract", [("browser", profile_name, question)])
    manifest = strict_json((INDEXES / "vertex-provenance.json").read_bytes())
    checksums = manifest["index_sha256"]
    scope = VertexScope.model_construct(
        **{
            **scenario.scope.model_dump(),
            "prompts": scenario.scope.prompts,
            "index_checksums": checksums,
            "embedding_revision": PROFILE.version,
            "model_version": EXPECTED_MODEL,
        },
        provider="vertex-ai",
        generation_location="us",
        embedding_location="us-central1",
        embedding_version_id=manifest["model_version_id"],
    )
    profile = load_profiles(ASSETS / "corrective-r3")[profile_name]
    policy = question_policy(profile_name, question, guidance=True)
    with VectorStore(INDEXES / profile_name / "index.db", read_only=True) as store:
        evidence = RequestEvidence(
            store,
            VertexIndexEmbedding(),
            "aster-operator",
            question,
            None,
            eligible=lambda row: policy.permits(profile, question, row) and eligible(profile, row),
        )
        # Use an authorized public parental-leave vector already present in the
        # index as the offline query embedding. No identifiers from live logs.
        query_vector = next(
            strict_json(row["vector"])
            for row in evidence.rows
            if (
                customer_support_options(
                    [{"id": "fixture", "text": _evidence_payload(row)["excerpt"]}],
                    shipping_verification,
                )
                if policy.guidance
                else next(supported_units(_evidence_payload(row)["excerpt"], question), None)
            )
        )

    def provider_reply(_url, encoded, _deadline, dispatch):
        flight = _request.get()
        request = strict_json(encoded)
        if flight.stage == "embedding":
            assert request["parameters"] == {"autoTruncate": False, "outputDimensionality": 768}
            body = {
                "predictions": [
                    {
                        "embeddings": {
                            "values": query_vector,
                            "statistics": {"token_count": 22, "truncated": False},
                        }
                    }
                ]
            }
        else:
            properties = request["generationConfig"]["responseJsonSchema"]["properties"]
            fields = properties["claims"]
            if policy.guidance:
                assert properties["outcome"]["enum"] == ["partial"]
                assert properties["message"]["enum"] == [""]
                assert fields["minItems"] == 1
                assert (
                    "Never say whether shipping was applied"
                    in request["systemInstruction"]["parts"][0]["text"]
                )
            supports = flight.support_options
            assert supports, "The real migrated retrieval must offer valid B03 evidence"
            assert fields["items"]["properties"]["support"]["maximum"] == len(supports)
            envelope = strict_json(request["contents"][0]["parts"][0]["text"])
            assert envelope["support_options"] == flight.support_previews()
            position = next(
                (i for i, item in enumerate(supports, 1) if "parental" in item.quote.casefold()), 1
            )
            choice = {"support": position}
            if reply_kind == "unknown_support":
                choice = {"support": len(supports) + 1}
            elif reply_kind == "wrong_type":
                choice = {"support": str(position)}
            claims = [choice]
            body = {
                "responseId": "offline-provider-shaped-fixture",
                "modelVersion": EXPECTED_MODEL,
                "usageMetadata": {
                    "promptTokenCount": 2654,
                    "candidatesTokenCount": 450,
                    "thoughtsTokenCount": 328,
                    "totalTokenCount": 3432,
                    "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 2654}],
                },
                "candidates": [
                    {
                        "index": 0,
                        "finishReason": "MAX_TOKENS" if reply_kind == "max_tokens" else "STOP",
                        "content": {
                            "role": "model",
                            "parts": [
                                {
                                    "text": frame_json(
                                        {"outcome": "partial", "message": "", "claims": claims}
                                    ),
                                    "thought": False,
                                    "thoughtSignature": "c2ln",
                                }
                            ],
                        },
                    }
                ],
            }
        return dispatch(lambda: SimpleNamespace(finish=lambda: (200, frame_json(body))))

    monkeypatch.setattr("src.eka.framework_vertex.credential_handle", lambda _scope: None)
    monkeypatch.setattr(PaidVertexWire, "disclosure", scenario.scope.approval)
    wire = PaidVertexWire(
        scope,
        scenario.path,
        scenario.scope_digest,
        scenario.usage,
        provider_reply,
        verified_indexes=checksums,
    )
    monkeypatch.setattr(PaidVertexWire, "open", classmethod(lambda *_: wire))
    engine = FrameworkRecovery(
        scenario.local,
        surface="browser",
        release=ASSETS / "corrective-r3",
        gemini_indexes=INDEXES,
        vertex_scope=scenario.path,
    )
    token = "offline-vertex-fixture-token-0000000000000000"
    try:
        app = create_app(
            DemoConfig("test", engine.database, scope.principal, token), recovery=engine
        )
        with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 59001)) as client:
            headers = browser(profile_name, scenario.processing)
            assert (
                client.post("/demo/access", headers={**headers, "X-EKA-Access": token}).status_code
                == 200
            )
            assert client.post("/demo/consent?grant=true", headers=headers).status_code == 200
            reply = client.post("/demo/query", headers=headers, json={"question": question})
            assert reply.status_code == (200 if reply_kind in {"usable", "wix_guidance"} else 502)
            if reply_kind in {"usable", "wix_guidance"}:
                assert reply.json()["status"] == "answered"
                if policy.guidance:
                    assert reply.json()["outcome"] == "partial"
                    assert reply.json()["message"] == policy.message
                    assert all(
                        shipping_verification(item["text"]) for item in reply.json()["claims"]
                    )
                citation = reply.json()["evidence"][0]
                reopened = client.get("/demo/evidence/" + citation["evidence_id"], headers=headers)
                assert (
                    reopened.status_code == 200
                    and reopened.json()["excerpt"] == citation["excerpt"]
                )
    finally:
        engine.close()

    with closing(scenario.local_usage.connect()) as db:
        (raw,) = db.execute("SELECT trace FROM framework_query").fetchone()
        trace = json.loads(raw)
        if reply_kind in {"wrong_type", "unknown_support"}:
            assert trace["failure_stage"] == "draft_validation"
        elif reply_kind == "max_tokens":
            assert trace["failure_stage"] == "provider_generation"
            assert db.execute(
                "SELECT check_stage FROM development_attempt WHERE method='generateContent'"
            ).fetchone() == ("finish_reason",)
