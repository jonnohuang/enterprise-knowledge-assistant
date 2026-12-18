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
    control = SimpleNamespace(scope=CUSTOMER_SCOPE, usage=SimpleNamespace(record_attempt=None))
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
