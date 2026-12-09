import asyncio
import json
import secrets
import shutil
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from eka import api
from eka.api import MAX_BODY, DemoConfig, create_app
from eka.embeddings import OfflineEmbedding
from eka.retrieval import VectorStore

CORPUS = Path("data/synthetic/ag-100")
QUESTION = {"question": "What does E42 mean?", "firmware": "2.3"}


def exchange(app, path, *, method="GET", headers=None, chunks=(), peer="127.0.0.1"):
    """Drive the ASGI boundary without an additional HTTP client dependency."""
    request_chunks = iter(chunks)
    messages = []
    body_finished = False

    async def receive():
        nonlocal body_finished
        if body_finished:
            await asyncio.Future()
        try:
            chunk = next(request_chunks)
        except StopIteration:
            body_finished = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.request", "body": chunk, "more_body": True}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "query_string": b"",
        "client": (peer, 9000),
        "server": ("localhost", 8000),
        "headers": [(b"host", b"localhost:8000")]
        + [(name.lower().encode(), value.encode()) for name, value in (headers or {}).items()],
    }
    asyncio.run(asyncio.wait_for(app(scope, receive, send), timeout=5))
    start = messages[0]
    body = b"".join(message.get("body", b"") for message in messages[1:])
    return start["status"], dict(start["headers"]), body


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "corpus.db"
    with VectorStore(path) as store:
        generation = store.publish(CORPUS, expected_generation=store.generation)
        store.build_index(OfflineEmbedding(), expected_generation=generation)
    return DemoConfig("test", path, "aster-operator", secrets.token_urlsafe(32))


@pytest.fixture
def http(config):
    def request(path, *, method="GET", payload=None, chunks=(), overrides=None, **settings):
        config_for_request = replace(config, **settings)
        headers = {
            "Authorization": "Bearer " + config_for_request.token,
            "Content-Type": "application/json",
        }
        headers.update(overrides or {})
        if payload is not None:
            chunks = [json.dumps(payload).encode()]
        status, response_headers, raw = exchange(
            create_app(config_for_request), path, method=method, headers=headers, chunks=chunks
        )
        assert response_headers[b"cache-control"] == b"no-store"
        return status, json.loads(raw)

    return request


def assert_error(response, status, code):
    actual, body = response
    assert actual == status
    assert UUID(body["request_id"]).version == 4
    assert set(body) == {"request_id", "error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    return body["error"]


def test_query_answer_and_independent_evidence_read(http):
    hint = str(uuid4())
    status, answer = http(
        "/v1/query",
        method="POST",
        payload={**QUESTION, "question": "  What does E42 mean? ", "request_id": hint},
    )
    assert status == 200
    assert UUID(answer["request_id"]).version == 4
    assert answer["request_id"] != hint
    assert answer["status"] == "answered"
    assert answer["abstention_reason"] is None
    evidence = {item["evidence_id"]: item for item in answer["evidence"]}
    assert answer["claims"] and evidence
    for claim in answer["claims"]:
        assert claim["evidence_ids"]
        for key in claim["evidence_ids"]:
            item = evidence[key]
            assert item["excerpt"] == claim["text"]
            assert set(item) == {
                "evidence_id",
                "document_id",
                "version_id",
                "title",
                "section",
                "start_line",
                "end_line",
                "excerpt",
                "url",
            }
            assert item["url"] == f"/v1/evidence/{key}"
            assert http(item["url"]) == (200, item)


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        ({"question": "What does E42 mean?"}, "ambiguous_firmware"),
        ({"question": "What is the warranty?"}, "insufficient_evidence"),
    ],
)
def test_abstention(http, payload, reason):
    status, body = http("/v1/query", method="POST", payload=payload)
    assert status == 200
    assert body["status"] == "abstained"
    assert body["abstention_reason"] == reason
    assert body["claims"] == body["evidence"] == []


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"{",
        b"[]",
        b"null",
        b'{"question":1}',
        b'{"question":"  "}',
        b'{"question":"a","question":"b"}',
        b'{"question":"a","tenant":"summit-lab"}',
        b'{"question":"a","groups":[]}',
        b'{"question":"a","account":"partner-operator"}',
        b'{"question":"a","firmware":""}',
        b'{"question":"a","firmware":null}',
        b'{"question":"a","request_id":null}',
        b'{"question":"a","request_id":"bad"}',
        b'{"question":"\\ud800"}',
        b'{"question":"\xff"}',
        json.dumps({"question": "a" * 2001}).encode(),
        json.dumps({"question": "a", "firmware": "b" * 65}).encode(),
        '{"question":"a"}'.encode("utf-16"),
    ],
)
def test_malformed_requests(http, raw):
    assert_error(http("/v1/query", method="POST", chunks=[raw]), 422, "invalid_request")


def test_media_type_and_stream_body_limit(http):
    assert_error(
        http("/v1/query", method="POST", chunks=[b"{}"], overrides={"Content-Type": "text/plain"}),
        422,
        "invalid_request",
    )
    body = json.dumps(QUESTION).encode().ljust(MAX_BODY)
    assert http("/v1/query", method="POST", chunks=[body[:8192], body[8192:]])[0] == 200
    assert_error(
        http("/v1/query", method="POST", chunks=[body[:8192], body[8192:], b" "]),
        413,
        "body_too_large",
    )


@pytest.mark.parametrize(("path", "method"), [("/v1/query", "POST"), ("/v1/evidence/nope", "GET")])
def test_authentication_and_endpoint_permission(config, http, path, method):
    status, headers, raw = exchange(create_app(config), path, method=method)
    assert headers[b"www-authenticate"] == b"Bearer"
    assert_error((status, json.loads(raw)), 401, "unauthenticated")
    assert_error(
        http(path, method=method, overrides={"Authorization": "Bearer wrong"}),
        401,
        "unauthenticated",
    )
    assert_error(http(path, method=method, allow_read=False), 403, "forbidden")


def test_local_boundary_and_configuration(config, monkeypatch):
    app = create_app(config)
    status, _, raw = exchange(
        app, "/healthz", peer="192.0.2.1", headers={"X-Forwarded-For": "127.0.0.1"}
    )
    assert_error((status, json.loads(raw)), 403, "forbidden")
    for setting in ({"mode": "production"}, {"token": ""}, {"principal_id": "admin"}):
        with pytest.raises(ValueError):
            replace(config, **setting)
    monkeypatch.setenv("EKA_DATABASE", str(config.database))
    monkeypatch.setenv("EKA_MODE", "production")
    with pytest.raises(ValueError):
        create_app()


def evidence_for(config, principal, document):
    with VectorStore(config.database, read_only=True) as store:
        hits = store.search(principal, "E42", OfflineEmbedding(), firmware="2.3", top_k=50)
    return next(hit["evidence_id"] for hit in hits if hit["document_id"] == document)


def remove(config, document):
    with VectorStore(config.database) as writer:
        writer.delete("harbor-lab", document, expected_generation=writer.generation)


def test_foreign_restricted_deleted_same_404(config, http):
    foreign = evidence_for(config, "partner-operator", "other-tenant")
    restricted = evidence_for(config, "aster-escalation", "escalation")
    public = evidence_for(config, "aster-operator", "e42-firmware-23")
    expected = assert_error(http("/v1/evidence/absent"), 404, "evidence_unavailable")
    for key in (foreign, restricted):
        assert (
            assert_error(
                http(
                    f"/v1/evidence/{key}",
                    overrides={
                        "X-Account": "aster-escalation",
                        "X-Tenant": "summit-lab",
                        "X-Groups": "network-oncall",
                    },
                ),
                404,
                "evidence_unavailable",
            )
            == expected
        )
    assert http(f"/v1/evidence/{restricted}", principal_id="aster-escalation")[0] == 200
    remove(config, "e42-firmware-23")
    assert assert_error(http(f"/v1/evidence/{public}"), 404, "evidence_unavailable") == expected


def test_readiness_missing_stale_incompatible(config, http, tmp_path):
    assert http("/healthz") == (200, {"status": "alive"})
    assert http("/readyz") == (200, {"status": "ready"})
    missing = tmp_path / "missing.db"
    assert_error(http("/readyz", database=missing), 503, "unavailable")
    assert not missing.exists()
    with VectorStore(config.database) as writer:

        class OtherProfile(OfflineEmbedding):
            profile = replace(OfflineEmbedding.profile, version="other")

        writer.build_index(OtherProfile(), expected_generation=writer.generation)
    assert_error(http("/readyz"), 503, "unavailable")
    assert_error(http("/v1/query", method="POST", payload=QUESTION), 503, "unavailable")
    with VectorStore(config.database) as writer:
        writer.build_index(OfflineEmbedding(), expected_generation=writer.generation)
    remove(config, "maintenance")
    assert_error(http("/readyz"), 503, "unavailable")


@pytest.mark.parametrize("route", ["query", "evidence"])
def test_revocation_while_serializing(config, http, monkeypatch, route):
    _, answer = http("/v1/query", method="POST", payload=QUESTION)
    cited = answer["evidence"][0]
    encode = api.jsonable_encoder

    def encode_then_revoke(value):
        payload = encode(value)
        remove(config, cited["document_id"])
        return payload

    monkeypatch.setattr(api, "jsonable_encoder", encode_then_revoke)
    if route == "query":
        response = http("/v1/query", method="POST", payload=QUESTION)
        assert_error(response, 503, "unavailable")
    else:
        response = http(cited["url"])
        assert_error(response, 404, "evidence_unavailable")
    assert cited["excerpt"] not in json.dumps(response)


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (api.InvalidGeneration, 502, "invalid_upstream_response"),
        (api.GenerationUnavailable, 503, "unavailable"),
        (TimeoutError, 504, "deadline_exceeded"),
        (RuntimeError, 503, "unavailable"),
    ],
)
def test_operational_error_messages_are_safe(http, monkeypatch, failure, status, code):
    def fail(*args, **kwargs):
        raise failure("internal detail")

    monkeypatch.setattr(api.QueryService, "query", fail)
    response = http("/v1/query", method="POST", payload=QUESTION)
    assert_error(response, status, code)
    assert "internal detail" not in json.dumps(response)


def test_same_origin_page_and_openapi(config):
    app = create_app(config)
    status, headers, page = exchange(app, "/")
    assert status == 200
    assert b"script-src 'self'" in headers[b"content-security-policy"]
    assert b'src="/ui.js"' in page and b'href="/ui.css"' in page
    assert exchange(app, "/ui.js")[0] == exchange(app, "/ui.css")[0] == 200
    schema = app.openapi()
    query = schema["paths"]["/v1/query"]["post"]
    body = query["requestBody"]["content"]["application/json"]["schema"]
    assert body["additionalProperties"] is False
    assert body["properties"]["request_id"]["format"] == "uuid"
    assert query["security"] == [{"HTTPBearer": []}]
    assert query["responses"]["422"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ErrorEnvelope"
    }


@pytest.mark.parametrize("change", ["revoked", "superseded"])
def test_evidence_after_republication(config, http, tmp_path, change):
    old = evidence_for(config, "aster-operator", "e42-firmware-23")
    copy = tmp_path / "corpus"
    shutil.copytree(CORPUS, copy)
    manifest = copy / "manifest.json"
    data = json.loads(manifest.read_text())
    data["revision"] = "ag100-r2"
    target = next(doc for doc in data["documents"] if doc["document_id"] == "e42-firmware-23")
    if change == "revoked":
        target["visibility"] = {"scope": "groups", "groups": ["network-oncall"]}
    else:
        target["state"] = "superseded"
    manifest.write_text(json.dumps(data))
    with VectorStore(config.database) as writer:
        generation = writer.publish(copy, expected_generation=writer.generation)
        writer.build_index(OfflineEmbedding(), expected_generation=generation)
    assert http("/readyz")[0] == 200
    expected = assert_error(http("/v1/evidence/absent"), 404, "evidence_unavailable")
    assert assert_error(http(f"/v1/evidence/{old}"), 404, "evidence_unavailable") == expected
    status, body = http("/v1/query", method="POST", payload=QUESTION)
    assert status == 200
    assert body["abstention_reason"] == "insufficient_evidence"
    assert body["claims"] == body["evidence"] == []


def test_ungrounded_draft_abstains(http, monkeypatch):
    def generate(self, request):
        return {
            "claims": [
                {"text": "unsupported claim", "evidence_ids": [request.evidence[0].evidence_id]}
            ],
            "abstention_reason": None,
            "finish_reason": "stop",
            "output_tokens": None,
        }

    monkeypatch.setattr(api.OfflineGeneration, "generate", generate)
    status, body = http("/v1/query", method="POST", payload=QUESTION)
    assert status == 200
    assert body["status"] == "abstained"
    assert body["abstention_reason"] == "unverified_grounding"
    assert body["claims"] == body["evidence"] == []
