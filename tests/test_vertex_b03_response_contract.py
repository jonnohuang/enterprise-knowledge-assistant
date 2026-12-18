"""Exercise the live-shaped B03 response boundary with network calls replaced."""

import json
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from time import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from scripts.check_paid_framework import ORIGIN, Scenario, browser
from scripts.prepare_vertex_owner_activation import OWNER_PRODUCT_LIMITS, PROMPTS, local_ledger
from src.eka.api import DemoConfig, create_app
from src.eka.corpus import _evidence_payload
from src.eka.egress import CampaignFailure
from src.eka.framework_pipeline import RequestEvidence, frame_json, strict_json
from src.eka.framework_profiles import question_policy, shipping_verification
from src.eka.framework_recording import _request
from src.eka.framework_recovery import FrameworkRecovery, _require_isolation
from src.eka.framework_vertex import (
    OWNER_PRODUCT_REFERENCE,
    VERTEX_RESERVATION_FLOORS,
    PaidVertexWire,
    VertexScope,
)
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
from src.eka.vertex_index_migration import _SCHEMA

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
    ("reply_kind", "owner_product"),
    [
        ("usable", False),
        ("unknown_support", False),
        ("wrong_type", False),
        ("max_tokens", False),
        ("wix_guidance", False),
        ("usable", True),
        ("wix_guidance", True),
    ],
)
def test_b03_live_shaped_reply_through_browser(tmp_path, monkeypatch, reply_kind, owner_product):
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
    if owner_product:
        fields = scope.model_dump()
        fields.update(
            expires_at=scope.starts_at + 7200,
            reference=OWNER_PRODUCT_REFERENCE,
            max_queries=20,
            max_attempts=40,
            max_wire_starts=40,
            incremental_nano_usd=5_000_000_000,
            cumulative_nano_usd=25_000_000_000,
            generation_input_rate=VERTEX_RESERVATION_FLOORS[1],
            generation_output_rate=VERTEX_RESERVATION_FLOORS[2],
            billed_output_limit=65_536,
            prompts=[],
            project=manifest["project"],
            provenance_sha256=sha256((INDEXES / "vertex-provenance.json").read_bytes()).hexdigest(),
            owner_product=OWNER_PRODUCT_LIMITS.model_dump(),
        )
        from pydantic import ValidationError

        for changes in (
            {"reference": scenario.scope.reference},
            {"owner_product": None},
            {"expires_at": scope.starts_at + 7201},
            {"max_wire_starts": 41},
            {"incremental_nano_usd": 5_000_000_001},
            {"cumulative_nano_usd": 25_000_000_001},
            {"profiles": [profile_name]},
            {"principal": "aster-escalation"},
            {"model_version": None},
            {"prompts": scenario.scope.model_dump()["prompts"]},
        ):
            with pytest.raises(ValidationError):
                VertexScope.model_validate(fields | changes)

        scope = VertexScope.model_validate(fields)
        raw = scope.model_dump_json().encode()
        scenario.path.write_bytes(raw)
        scenario.scope_digest = sha256(raw).hexdigest()
        scenario.processing = scope.approval + ":" + scenario.scope_digest[:24]
        # Register the same local schema as the Mac launcher against fresh fixture state.
        Path(scope.local_state).joinpath("development-usage.sqlite3").unlink()
        Path(scope.local_state).rmdir()
        local_ledger(scope, scenario.scope_digest)
        budget = scope.budget_type()(
            scope.reference,
            scope.starts_at,
            scope.expires_at,
            scope.cumulative_nano_usd,
            *VERTEX_RESERVATION_FLOORS,
            scope.tariff_record,
        )
        with closing(scenario.usage.connect()) as db, db:
            db.executescript(_SCHEMA)
            db.execute("UPDATE development_billed_output_limit SET token_limit=65536")
            db.execute(
                "INSERT INTO development_spend_approval VALUES (?,?)",
                (scope.reference, budget.binding),
            )
            db.execute(
                "INSERT INTO framework_paid_lease VALUES (?,?)",
                (scope.reference, scenario.scope_digest),
            )
    wire_bytes = []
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
        wire_bytes.append((_url, sha256(encoded.encode()).hexdigest()))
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
    if owner_product:
        assert wire.remaining() == 40
        wire.allow("browser", profile_name, scope.principal, "Where can I learn more about this?")
        for surface, corpus, principal in (
            ("bearer", profile_name, scope.principal),
            ("browser", "unapproved-corpus", scope.principal),
            ("browser", profile_name, "aster-escalation"),
        ):
            with pytest.raises(CampaignFailure):
                wire.allow(surface, corpus, principal, question)
        with pytest.raises(ValueError, match="Bearer profile"):
            FrameworkRecovery(
                scenario.local,
                surface="bearer",
                bearer_profile=profile_name,
                release=ASSETS / "corrective-r3",
                gemini_indexes=INDEXES,
                vertex_scope=scenario.path,
            )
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
            if owner_product:
                for request_headers in (headers, {**headers, "Origin": "http://other.invalid"}):
                    denied = client.post(
                        "/demo/query", headers=request_headers, json={"question": question}
                    )
                    assert denied.status_code == 403
                assert not wire_bytes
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
                if owner_product:
                    # Put the settled fixture outside the provider's pacing window.
                    with closing(scenario.usage.connect()) as db, db:
                        db.execute("UPDATE development_attempt SET started=?", (time() - 61,))
                    repeat = client.post(
                        "/demo/query", headers=headers, json={"question": question}
                    )
                    assert repeat.status_code == 200 and repeat.json()["status"] == "answered"
                    assert len(wire_bytes) == 4 and wire_bytes[:2] == wire_bytes[2:]
                    assert wire.remaining() == 36
                    assert (
                        client.post("/demo/consent?grant=false", headers=headers).status_code == 200
                    )
                    assert (
                        client.post(
                            "/demo/query", headers=headers, json={"question": question}
                        ).status_code
                        == 403
                    )
                    assert len(wire_bytes) == 4
                    # Re-consent to reopen evidence and exercise lease exhaustion below.
                    assert (
                        client.post("/demo/consent?grant=true", headers=headers).status_code == 200
                    )
                citation = reply.json()["evidence"][0]
                reopened = client.get("/demo/evidence/" + citation["evidence_id"], headers=headers)
                assert (
                    reopened.status_code == 200
                    and reopened.json()["excerpt"] == citation["excerpt"]
                )
    finally:
        engine.close()

    if owner_product:
        assert len(wire_bytes) == 4
        with monkeypatch.context() as patch:
            patch.setattr("src.eka.framework_gemini.time", lambda: scope.expires_at)
            with pytest.raises(CampaignFailure):
                wire.allow("browser", profile_name, scope.principal, question)
        with closing(scenario.usage.connect()) as db, db:
            db.execute("UPDATE development_spend SET accounted=1250000000")
        assert wire.remaining(preflight=True) == 0  # exact incremental limit
        with closing(scenario.usage.connect()) as db, db:
            db.execute("UPDATE development_spend SET accounted=1")
            for index in range(5, 41):
                db.execute(
                    "INSERT INTO development_attempt(id,day,started,model,method) VALUES (?, ?, ?, ?, ?)",
                    (index, "fixture", time() - 61, EXPECTED_MODEL, "generateContent"),
                )
                db.execute("INSERT INTO development_spend VALUES (?, 1, 1, 1, 1, 1, 0)", (index,))
                db.execute(
                    "INSERT INTO framework_paid_link VALUES (?, ?, ?, ?, 'generation', '', '', 'started')",
                    (index, scope.reference, index, f"fixture-{index}"),
                )
                if index == 39:
                    assert wire.remaining(db) == 1
            assert wire.remaining(db) == 0
        return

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
