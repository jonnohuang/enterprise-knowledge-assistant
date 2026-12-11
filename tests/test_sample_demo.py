import json
import secrets

import pytest
from test_api import exchange
from test_hosted_campaign import http

from eka import development, sample_demo
from eka.api import DemoConfig, create_app
from eka.sample_demo import SampleRuntime


@pytest.mark.parametrize("model", sample_demo.EMBEDDING_MODELS)
def test_user_hosted_sample_builds_once_and_answers_with_current_evidence(
    tmp_path, monkeypatch, model
):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-api-value-for-mock-only")
    monkeypatch.setenv("EKA_DEVELOPMENT_STATE", str(tmp_path / "usage"))
    monkeypatch.setenv("EKA_EMBEDDING_MODEL", model)
    monkeypatch.setenv("EKA_EMBEDDING_DIMENSIONS", "1536")
    monkeypatch.setenv("EKA_GENERATION_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(sample_demo, "check_curl", lambda: None)
    monkeypatch.setattr(development, "SAMPLE_INTERVAL_SECONDS", 0)
    requests = []

    def wire(url, _credential, data, _deadline):
        request = json.loads(data)
        requests.append((url.rsplit("/", 1)[-1], request))
        if url.endswith(":embedContent"):
            return 200, json.dumps({"embedding": {"values": [1.0] * 1536}}).encode()
        evidence = json.loads(request["contents"][0]["parts"][0]["text"])["evidence"]
        (source,) = evidence
        draft = {"evidence_ids": [source["evidence_id"]], "abstention_reason": None}
        return 200, json.dumps(
            {
                "modelVersion": "gemini-3.5-flash-lite",
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(draft)}]}}
                ],
                "usageMetadata": {
                    "promptTokenCount": 30,
                    "candidatesTokenCount": 10,
                    "totalTokenCount": 40,
                },
            }
        ).encode()

    monkeypatch.setattr(sample_demo, "_request", wire)
    runtime = SampleRuntime.from_env()
    db = tmp_path / "sample.db"
    first = runtime.prepare(db)
    assert runtime.prepare(db) == first
    assert len(requests) == 1

    config = DemoConfig(
        "test",
        db,
        "aster-operator",
        secrets.token_urlsafe(),
        provider="gemini-sample",
        browser_sessions=True,
    )
    app = create_app(config, hosted=runtime)
    assert http(app, config, "/readyz")[0] == 200
    status, samples = http(app, config, "/demo/samples", authorized=False)
    assert status == 200 and len(samples) == 2
    assert http(app, config, "/v1/query", {"question": "An arbitrary question"})[0] == 403
    assert len(requests) == 1
    browser = {"X-EKA-Demo": "browser", "Origin": "http://localhost:8000"}
    assert (
        exchange(app, "/demo/session?role=aster-escalation", method="POST", headers=browser)[0]
        == 403
    )
    status, headers, raw = exchange(app, "/demo/session", method="POST", headers=browser)
    assert status == 200 and json.loads(raw)["role"] == "aster-operator"
    browser["Cookie"] = headers[b"set-cookie"].decode().split(";")[0]
    status, _, raw = exchange(
        app,
        "/demo/query",
        method="POST",
        headers={**browser, "Content-Type": "application/json"},
        chunks=[json.dumps({"question": samples[0]["question"]}).encode()],
    )
    result = json.loads(raw)
    assert status == 200 and result["status"] == "answered"
    (citation,) = result["evidence"]
    assert citation["excerpt"] == result["claims"][0]["text"]
    status, _, raw = exchange(app, citation["url"].replace("/v1/", "/demo/"), headers=browser)
    assert status == 200 and json.loads(raw) == citation
    assert [url for url, _ in requests] == [
        f"{model}:embedContent",
        f"{model}:embedContent",
        "gemini-3.5-flash-lite:generateContent",
    ]
    document, query = [body for _, body in requests[:2]]
    assert document["outputDimensionality"] == query["outputDimensionality"] == 1536
    if model == "gemini-embedding-2":
        assert "taskType" not in document and "taskType" not in query
        assert document["content"]["parts"][0]["text"].startswith("title: none | text: ")
        assert query["content"]["parts"][0]["text"].startswith("task: search result | query: ")
    else:
        assert document["taskType"] == "RETRIEVAL_DOCUMENT"
        assert query["taskType"] == "RETRIEVAL_QUERY"


@pytest.mark.parametrize("credential", ["", "sbx-cs-synthetic-placeholder"])
def test_public_hosted_requires_personal_key(monkeypatch, credential):
    monkeypatch.setenv("GEMINI_API_KEY", credential)
    with pytest.raises(ValueError, match="Set your Gemini API key"):
        SampleRuntime.from_env()
