"""Contract checks only. No provider calls or runtime queries."""

import json
from types import SimpleNamespace

import pytest

from src.eka.egress import CampaignFailure
from src.eka.framework_gemini import GeminiIndexEmbedding, PaidGeminiWire
from src.eka.framework_recording import CUSTOMER_SCOPE, RecordingTransport
from src.eka.framework_recovery import FrameworkRecovery
from src.eka.framework_vertex import PaidVertexWire, VertexScope
from src.eka.hosted import EmbeddingRequest
from src.eka.knowledge import ROUTINE
from src.eka.portfolio_hosted import PROFILE


def test_unpublished_or_ambiguous_vertex_scope_fails_before_credentials(tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail("Unexpected credential lookup")

    monkeypatch.setattr("src.eka.framework_vertex.credential_handle", forbidden)
    for surface in ("browser", "bearer"):
        with pytest.raises(ValueError, match="exclusive Vertex"):
            FrameworkRecovery(
                tmp_path,
                surface=surface,
                release=tmp_path,
                gemini_indexes=tmp_path,
                vertex_scope=tmp_path / "unpublished",
            )
        with pytest.raises(ValueError, match="exactly one"):
            FrameworkRecovery(
                tmp_path,
                surface=surface,
                release=tmp_path,
                gemini_indexes=tmp_path,
                vertex_scope=tmp_path,
                gemini_scope=tmp_path,
            )


def test_vertex_wire_contract(monkeypatch):
    wire = object.__new__(PaidVertexWire)
    wire.scope = VertexScope.model_construct(
        project="example-project",
        embedding_location="us-central1",
        generation_location="us",
        model_version=ROUTINE,
    )
    control = SimpleNamespace(
        scope=CUSTOMER_SCOPE, usage=SimpleNamespace(record_attempt=None, grounded=False)
    )
    transport = RecordingTransport(control, paid_wire=wire, index_embedding=GeminiIndexEmbedding())
    request = EmbeddingRequest(PROFILE.name, "RETRIEVAL_QUERY", 768, ("Product overview",))
    method, data = transport.encode(request)
    assert data == {
        "instances": [{"task_type": "RETRIEVAL_QUERY", "content": "Product overview"}],
        "parameters": {"autoTruncate": False, "outputDimensionality": 768},
    }
    base = "https://us-central1-aiplatform.googleapis.com/v1/projects/example-project/locations/us-central1/publishers/google/models/"
    generation = (
        "https://aiplatform.us.rep.googleapis.com/v1/projects/example-project/"
        "locations/us/publishers/google/models/gemini-3.1-flash-lite:generateContent"
    )
    assert transport.request_url(ROUTINE, "generateContent") == generation
    with pytest.raises(CampaignFailure):
        transport.request_url(ROUTINE, "embedContent")
    url = base + PROFILE.name + ":predict"
    encoded = json.dumps(data, separators=(",", ":"))
    transport.verify_dispatch(request, url, encoded)
    with pytest.raises(CampaignFailure):
        transport.verify_dispatch(request, url.replace("example-project", "other-project"), encoded)
    with pytest.raises(CampaignFailure):
        transport.verify_dispatch(request, url, encoded.replace("false", "true"))
    assert transport.request_url(PROFILE.name, method) == url
    stats = {"token_count": 3.0, "truncated": False}
    result = {"predictions": [{"embeddings": {"statistics": stats, "values": [1.0] * 768}}]}
    assert wire.read_usage(result, True) == (3, 0)
    monkeypatch.setattr(PaidGeminiWire, "send", lambda *_: (200, json.dumps(result)))

    def decode():
        return wire.send(1, url, encoded, 0, SimpleNamespace(stage="embedding"), None)

    assert json.loads(decode()[1])["usageMetadata"]["promptTokenCount"] == 3
    stats["truncated"] = True
    with pytest.raises(CampaignFailure):
        decode()
    del stats["token_count"]
    with pytest.raises(CampaignFailure):
        wire.read_usage(result, True)


def test_vertex_migration_rejects_partial_publication(tmp_path):
    from src.eka.vertex_index_migration import Input, publish

    output = tmp_path / "vertex-indexes"
    with pytest.raises(ValueError, match="complete Vertex release"):
        publish(tmp_path, output, [Input("employee-knowledge", "one", "{}")], {})
    assert not output.exists()


def test_same_backend_provenance_rejects_prior_and_partial_indexes(tmp_path):
    from hashlib import sha256

    from src.eka.framework_profiles import HOSTED_SHA256, LOCK_SHA256
    from src.eka.framework_vertex_index import (
        LOCATION,
        PROFILE,
        PROJECT,
        REFERENCE,
        verified_provenance,
    )

    artifact = tmp_path / "vertex-provenance.json"
    fingerprints = {"employee-knowledge": "a" * 64, "wix-support": "b" * 64}
    manifest = {
        "authority": REFERENCE,
        "project": PROJECT,
        "location": LOCATION,
        "model": PROFILE.name,
        "dimension": PROFILE.dimension,
        "embedding_profile": PROFILE.version,
        "task_type": "RETRIEVAL_DOCUMENT",
        "model_version_id": "test-version",
        "profile_lock_sha256": LOCK_SHA256,
        "source_index_sha256": HOSTED_SHA256,
        "counts": {"employee-knowledge": 3677, "wix-support": 470},
        "index_sha256": fingerprints,
    }
    from src.eka.knowledge_profiles import SOURCE_NOTICES

    notices = tmp_path / "data-notices.txt"
    notices.write_text(SOURCE_NOTICES, encoding="utf-8")
    manifest["data_notices_sha256"] = sha256(notices.read_bytes()).hexdigest()
    raw = json.dumps(manifest).encode()
    artifact.write_bytes(raw)
    assert verified_provenance(tmp_path, sha256(raw).hexdigest(), "test-version") == fingerprints
    notices.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="same-backend"):
        verified_provenance(tmp_path, sha256(raw).hexdigest(), "test-version")
    notices.write_text(SOURCE_NOTICES, encoding="utf-8")
    with pytest.raises(ValueError, match="pinned"):
        verified_provenance(tmp_path, None, "test-version")
    for mutation in (
        {"index_sha256": HOSTED_SHA256},
        {"counts": {"employee-knowledge": 3677, "wix-support": 469}},
    ):
        raw = json.dumps({**manifest, **mutation}).encode()
        artifact.write_bytes(raw)
        with pytest.raises(ValueError, match="same-backend"):
            verified_provenance(tmp_path, sha256(raw).hexdigest(), "test-version")


def test_migration_records_one_paid_attempt_before_send_and_reuses_result(monkeypatch, tmp_path):
    from contextlib import closing

    from src.eka import development_spend as spend
    from src.eka import vertex_index_migration as migration

    usage = migration.MigrationUsage(tmp_path / "disposable")
    with closing(usage.connect()) as db, db:
        db.execute("INSERT INTO development_spending_window VALUES (1, ?)", (spend.WINDOW,))
    item = migration.Input("employee-knowledge", "frozen-chunk", "{}")
    budget = migration.prepare_lease(usage, "fixture", migration.plan([item], 300), 300, "fixture")
    config = json.dumps(
        {
            "modelVersionId": "v1",
            "predictions": [
                {
                    "embeddings": {
                        "statistics": {"token_count": 4, "truncated": False},
                        "values": [1.0] * 768,
                    },
                }
            ],
        }
    ).encode()
    starts = []

    def controlled_request(_args, _config, _deadline, dispatch):
        def start():
            with closing(usage.connect()) as db:
                assert db.execute(
                    "SELECT started, vector FROM eka_vertex_migration_result"
                ).fetchone() == (0, None)
                assert db.execute("SELECT reserved FROM development_spend").fetchone() == (
                    item.reserve * 300,
                )
            starts.append(True)
            return SimpleNamespace(finish=lambda: (200, config))

        return dispatch(start)

    monkeypatch.setattr(migration, "_start_bounded_request", controlled_request)
    monkeypatch.setattr(migration, "credential_handle", lambda _: "disposable")
    monkeypatch.setattr(migration, "_sandbox_proxy", lambda: "unused")
    assert migration.migrate_one(usage, budget, None, item, ...) == "v1"
    with closing(usage.connect()) as db:
        rows = migration.read_results(db)
        assert rows[(item.profile, item.chunk_id)][:2] == (item.fingerprint, "v1")
        assert db.execute("SELECT accounted, reported_input FROM development_spend").fetchone() == (
            1200,
            4,
        )
    with pytest.raises(migration.sqlite3.IntegrityError):
        migration.migrate_one(usage, budget, None, item, "v1")
    assert starts == [True]
