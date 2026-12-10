import json
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import replace
from hashlib import sha256
from time import monotonic

import pytest

from eka.evaluate_smoke import (
    APPROVED_LIMITS,
    DISCOVERY_APPROVAL,
    FIXTURES,
    evaluate_smoke,
    load_fixtures,
    main,
)
from eka.gemini_http import (
    LIVE_EMBEDDING_PROFILE,
    SANDBOX_PLACEHOLDER_PREFIX,
    GeminiHTTP,
    SmokeLimits,
    _request,
)
from eka.hosted import EMBEDDING_PROFILE, GENERATION_MODEL, EmbeddingRequest, HostedFailure
from eka.query import GenerationUnavailable

KEY = "synthetic-key-for-http-tests"
VERSION = "gemini-3.1-flash-lite-test"
LIMITS = SmokeLimits(256, 2048, 100, 250, 1500, 2_000_000)
DOCUMENT = EmbeddingRequest(
    LIVE_EMBEDDING_PROFILE.name, "RETRIEVAL_DOCUMENT", 768, ("Synthetic training dial.",)
)


class Curl:
    def __init__(self, monkeypatch, respond, *, expected_key=KEY):
        self.calls = []
        self.commands = []
        self.killed = self.reaped = False
        self.command = None
        self.returncode = None
        self.respond = respond
        self.expected_key = expected_key
        monkeypatch.setattr("eka.gemini_http.subprocess.Popen", self.start)

    def start(self, args, *, stdin, stdout, stderr):
        assert stdin == stdout == subprocess.PIPE
        assert stderr == subprocess.DEVNULL
        assert args[:4] == ["curl", "--disable", "--config", "-"]
        assert self.expected_key not in " ".join(args)
        assert "--location" not in args and "--retry" not in args
        assert args[args.index("--max-filesize") + 1] == "65536"
        self.command = args
        self.commands.append(args)
        self.returncode = None
        return self

    def communicate(self, config, *, timeout):
        url, mime, key, *payload = [shlex.split(line)[2] for line in config.decode().splitlines()]
        limit = 30 if url.endswith(":generateContent") else 5
        assert 0 < timeout <= limit
        assert 0 < float(self.command[self.command.index("--max-time") + 1]) <= limit
        assert url.startswith("https://generativelanguage.googleapis.com/v1beta/models/")
        assert mime == "Content-Type: application/json"
        assert key == f"x-goog-api-key: {self.expected_key}"
        self.calls.append((url, json.loads(payload[0]) if payload else None))
        status, body = self.respond(*self.calls[-1])
        self.returncode = 0
        return json.dumps(body).encode() + f"\n{status}".encode(), None

    def poll(self):
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.reaped = True


def embed_response():
    return {"embedding": {"values": [3.0] + [0.0] * 767}}


def reply(url, payload):
    if url.endswith(":embedContent"):
        return 200, embed_response()
    data = json.loads(payload["contents"][0]["parts"][0]["text"])
    (source,) = data["evidence"]
    return 200, {
        "modelVersion": VERSION,
        "candidates": [
            {
                "finishReason": "STOP",
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "claims": [
                                        {
                                            "text": source["excerpt"],
                                            "evidence_ids": [source["evidence_id"]],
                                        }
                                    ],
                                    "abstention_reason": None,
                                }
                            )
                        }
                    ]
                },
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 150,
            "candidatesTokenCount": 50,
            "thoughtsTokenCount": 10,
            "totalTokenCount": 210,
        },
    }


@pytest.mark.parametrize("key", ["AIza" + "a" * 35, "AQ." + "a_-" * 16])
def test_smoke_through_real_adapter_boundaries_with_mock_http(monkeypatch, key):
    curl = Curl(monkeypatch, reply, expected_key=key)
    transport = GeminiHTTP(key, VERSION, LIMITS)
    assert key not in repr(transport)
    assert LIVE_EMBEDDING_PROFILE != EMBEDDING_PROFILE
    assert evaluate_smoke(transport)
    (doc_url, doc), (query_url, query), (generation_url, generation) = curl.calls
    assert doc_url == query_url
    assert doc_url.endswith("/gemini-embedding-001:embedContent")
    assert generation_url.endswith("/gemini-3.1-flash-lite:generateContent")
    assert doc == {
        "model": "models/gemini-embedding-001",
        "content": {
            "parts": [
                {
                    "text": "Turn the blue dial to position three to start the fictional Juniper training timer."
                }
            ]
        },
        "taskType": "RETRIEVAL_DOCUMENT",
        "outputDimensionality": 768,
    }
    assert query == dict(
        doc,
        taskType="RETRIEVAL_QUERY",
        content={"parts": [{"text": "How do I start the fictional Juniper training timer?"}]},
    )
    data = json.loads(generation["contents"][0]["parts"][0]["text"])
    assert data.keys() == {"question", "firmware", "evidence"}
    assert data["evidence"][0].keys() == {"evidence_id", "excerpt"}
    assert data["evidence"][0]["excerpt"] == doc["content"]["parts"][0]["text"]
    assert len(data["evidence"][0]["evidence_id"]) == 64
    assert generation["generationConfig"]["maxOutputTokens"] == 512
    assert generation["generationConfig"]["responseMimeType"] == "application/json"
    assert generation.keys() == {"systemInstruction", "contents", "generationConfig"}
    assert transport.usage() == {
        "attempts": 3,
        "reserved_tokens": 3072,
        "reserved_nano_usd": 1_331_200,
        "embedding_input_reserved": 512,
        "generation_input_reported": 150,
        "generation_output_reported": 60,
    }
    with pytest.raises(HostedFailure, match="^Hosted provider limit$"):
        transport(DOCUMENT, timeout_seconds=5)
    assert len(curl.calls) == 3


@pytest.mark.parametrize(
    "mode", ["missing_usage", "wrong_version", "truncated", "over_usage", "bad_json", "paraphrase"]
)
def test_generation_failures_and_exact_grounding(monkeypatch, mode):
    def respond(url, payload):
        status, body = reply(url, payload)
        if not url.endswith(":generateContent"):
            return status, body
        candidate = body["candidates"][0]
        part = candidate["content"]["parts"][0]
        if mode == "missing_usage":
            del body["usageMetadata"]
        elif mode == "wrong_version":
            body["modelVersion"] = "unexpected"
        elif mode == "truncated":
            candidate["finishReason"] = "MAX_TOKENS"
        elif mode == "over_usage":
            body["usageMetadata"]["promptTokenCount"] = 3000
        elif mode == "bad_json":
            part["text"] = KEY
        else:
            part["text"] = part["text"].replace("Turn the blue dial", "Move the blue dial")
        return status, body

    curl = Curl(monkeypatch, respond)
    transport = GeminiHTTP(KEY, VERSION, LIMITS)
    if mode == "paraphrase":
        assert not evaluate_smoke(transport)
    else:
        with pytest.raises(GenerationUnavailable, match="^Generation provider failed$"):
            evaluate_smoke(transport)
        assert transport.failure == "unavailable"
        assert transport.usage()["generation_output_reported"] == 0
    assert len(curl.calls) == 3


@pytest.mark.parametrize(
    "error, reason",
    [
        (429, "quota"),
        (302, "unavailable"),
        (500, "unavailable"),
        (200, "unavailable"),
        (subprocess.TimeoutExpired(KEY, 5), "timeout"),
        (KeyboardInterrupt(), None),
    ],
)
def test_failure_keeps_reservation_stops_and_redacts(monkeypatch, error, reason):
    def respond(*_):
        if isinstance(error, BaseException):
            raise error
        return error, {"providerError": KEY}

    curl = Curl(monkeypatch, respond)
    transport = GeminiHTTP(KEY, VERSION, LIMITS)
    if reason:
        with pytest.raises(HostedFailure, match=f"^Hosted provider {reason}$"):
            transport(DOCUMENT, timeout_seconds=5)
    else:
        with pytest.raises(KeyboardInterrupt):
            transport(DOCUMENT, timeout_seconds=5)
    assert curl.reaped
    assert curl.killed == isinstance(error, BaseException)
    assert transport.usage()["embedding_input_reserved"] == LIMITS.embedding_input
    with pytest.raises(HostedFailure, match="^Hosted provider limit$"):
        transport(DOCUMENT, timeout_seconds=5)
    assert len(curl.calls) == 1


@pytest.mark.parametrize("text", ["x" * 1201, "🟦" * 500])
def test_oversize_request_is_blocked_before_dispatch(monkeypatch, text):
    curl = Curl(monkeypatch, reply)
    transport = GeminiHTTP(KEY, VERSION, LIMITS)
    with pytest.raises(HostedFailure, match="^Hosted provider limit$"):
        transport(replace(DOCUMENT, texts=(text,)), timeout_seconds=5)
    assert not curl.calls and transport.usage()["attempts"] == 0


def test_oversize_response_is_rejected(monkeypatch):
    curl = Curl(monkeypatch, lambda *_: (200, "x" * 65536))
    with pytest.raises(HostedFailure, match="^Hosted provider unavailable$"):
        GeminiHTTP(KEY, VERSION, LIMITS)(DOCUMENT, timeout_seconds=5)
    assert curl.reaped


@pytest.mark.parametrize("prefix", ["AIza", "AQ."])
@pytest.mark.parametrize(
    "suffix", [" ", "\t", "\r", "\nheader=unexpected", "\x00", '"', "'", "\\", ".", "=", ";", "#"]
)
def test_credential_rejects_unsafe_characters_before_dispatch(monkeypatch, prefix, suffix):
    curl = Curl(monkeypatch, reply)
    with pytest.raises(ValueError, match="^Invalid Gemini API key format$"):
        GeminiHTTP(prefix + "a" * 35 + suffix, VERSION, LIMITS)
    assert not curl.calls


@pytest.mark.parametrize("key", ["AQ." + "a" * 19, "AQ." + "a" * 126, "XX." + "a" * 35])
def test_authorization_key_requires_prefix_and_bounded_suffix(key):
    with pytest.raises(ValueError, match="^Invalid Gemini API key format$"):
        GeminiHTTP(key, VERSION, LIMITS)


def test_spend_is_checked_before_dispatch(monkeypatch):
    curl = Curl(monkeypatch, reply)
    with pytest.raises(ValueError, match="^Approved Gemini spend cap cannot cover the smoke$"):
        replace(LIMITS, spend=1)
    assert not curl.calls


def test_fixture_change_fails_even_with_recomputed_checksums(tmp_path):
    root = shutil.copytree(FIXTURES, tmp_path / "fixtures")
    case = root / "case.json"
    old = sha256(case.read_bytes()).hexdigest()
    case.write_text("{}\n")
    manifest = root / "fixtures.sha256"
    manifest.write_text(manifest.read_text().replace(old, sha256(case.read_bytes()).hexdigest()))
    with pytest.raises(ValueError, match="^Gemini smoke fixture checksum mismatch$"):
        load_fixtures(root)


def test_deadline_terminates_and_reaps_process(monkeypatch):
    start = subprocess.Popen
    children = []

    def sleeping_curl(_argv, **kwargs):
        child = start([sys.executable, "-c", "import time; time.sleep(60)"], **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr("eka.gemini_http.subprocess.Popen", sleeping_curl)
    transport = GeminiHTTP(KEY, VERSION, LIMITS)
    with pytest.raises(HostedFailure, match="^Hosted provider timeout$"):
        transport(DOCUMENT, timeout_seconds=0.25)
    (child,) = children
    assert child.returncode < 0


def test_overlapping_attempt_stops_run_before_second_dispatch(monkeypatch):
    transport = GeminiHTTP(KEY, VERSION, LIMITS)

    def respond(*_):
        with pytest.raises(HostedFailure, match="^Hosted provider limit$"):
            transport(DOCUMENT, timeout_seconds=5)
        return 200, embed_response()

    curl = Curl(monkeypatch, respond)
    with pytest.raises(HostedFailure, match="^Hosted provider limit$"):
        transport(DOCUMENT, timeout_seconds=5)
    assert len(curl.calls) == 1


def test_metadata_get_sends_key_on_private_stdin_without_post_data(monkeypatch):
    key = "AQ." + "a" * 30
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001"
    metadata = {"name": "models/gemini-embedding-001"}
    curl = Curl(monkeypatch, lambda *_: (200, metadata), expected_key=key)
    status, response = _request(url, key, None, monotonic() + 5)
    assert status == 200 and json.loads(response) == metadata
    assert curl.calls == [(url, None)]


def preflight_reply(url, payload):
    name = url.rsplit("/", 1)[-1]
    if payload is None:
        method = "embedContent" if "embedding" in name else "generateContent"
        return 200, {
            "name": f"models/{name}",
            "supportedGenerationMethods": [method],
            "inputTokenLimit": 8192,
            "outputTokenLimit": 1024,
        }
    if url.endswith(":countTokens"):
        return 200, {"totalTokens": 150 if GENERATION_MODEL in url else 20}
    status, body = reply(url, payload)
    if url.endswith(":generateContent"):
        body["modelVersion"] = f"{GENERATION_MODEL}-001"
    return status, body


@pytest.fixture
def live_cli(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smoke",
            "live",
            "--approval",
            DISCOVERY_APPROVAL,
            "--discover-generation-version",
            "--confirm-free-tier",
        ],
    )
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("eka.evaluate_smoke.getpass", lambda _: KEY)
    monkeypatch.setattr("eka.evaluate_smoke.check_curl", lambda: None)


def test_live_cli_counts_exact_inference_payload_and_discovers_version(
    live_cli, monkeypatch, capsys, tmp_path
):
    # macOS temp paths can traverse /var -> /private/var.
    actual = tmp_path / "private" / "var"
    actual.mkdir(parents=True)
    alias = tmp_path / "var"
    alias.symlink_to(actual, target_is_directory=True)
    (alias / "folders").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(alias / "folders"))
    curl = Curl(monkeypatch, preflight_reply)
    with pytest.raises(SystemExit) as exited:
        main()
    assert exited.value.code == 0
    assert [url.rsplit("/", 1)[-1] for url, _ in curl.calls] == [
        "gemini-embedding-001",
        GENERATION_MODEL,
        "gemini-embedding-001:countTokens",
        "gemini-embedding-001:countTokens",
        f"{GENERATION_MODEL}:countTokens",
        "gemini-embedding-001:embedContent",
        "gemini-embedding-001:embedContent",
        f"{GENERATION_MODEL}:generateContent",
    ]
    payloads = [payload for _, payload in curl.calls]
    assert payloads[2]["contents"] == [payloads[5]["content"]]
    assert payloads[3]["contents"] == [payloads[6]["content"]]
    assert payloads[4]["generateContentRequest"] == {
        "model": f"models/{GENERATION_MODEL}",
        **payloads[7],
    }
    output = capsys.readouterr().out
    assert KEY not in output
    result = json.loads(output)
    assert result["status"] == "passed"
    assert result["model_version"] == f"{GENERATION_MODEL}-001"
    assert result["preflight"]["input_tokens"] == {"document": 20, "query": 20, "generation": 150}
    assert result["preflight"]["elapsed_ms"].keys() == {
        "gemini-embedding-001_metadata",
        f"{GENERATION_MODEL}_metadata",
        "document_count",
        "query_count",
        "generation_count",
    }
    assert result["inference_elapsed_ms"].keys() == {
        "RETRIEVAL_DOCUMENT",
        "RETRIEVAL_QUERY",
        "generation",
    }
    assert result["preflight"]["attempts"] + result["usage"]["attempts"] == 8
    assert result["usage"]["reserved_nano_usd"] == 2_099_200


@pytest.mark.parametrize("failure_at", [1, 2, 3, 4, 5])
def test_preflight_failure_stops_before_inference(monkeypatch, failure_at):
    calls = 0

    def respond(url, payload):
        nonlocal calls
        calls += 1
        if calls == failure_at:
            return 403, {"error": KEY}
        return preflight_reply(url, payload)

    curl = Curl(monkeypatch, respond)
    transport = GeminiHTTP(KEY, None, APPROVED_LIMITS, discover_generation_version=True)
    preflight = {}
    with pytest.raises(HostedFailure, match="^Hosted provider unavailable$"):
        evaluate_smoke(transport, preflight=preflight)
    assert preflight["attempts"] == len(curl.calls) == failure_at
    assert transport.usage()["attempts"] == 0
    assert KEY not in repr(preflight)


@pytest.mark.parametrize("value", [None, True, 0, 4097])
def test_generation_count_must_be_valid_and_within_ceiling(monkeypatch, value):
    def respond(url, payload):
        if url.endswith(f"{GENERATION_MODEL}:countTokens"):
            return 200, {"totalTokens": value}
        return preflight_reply(url, payload)

    curl = Curl(monkeypatch, respond)
    transport = GeminiHTTP(KEY, None, APPROVED_LIMITS, discover_generation_version=True)
    with pytest.raises(ValueError, match="Invalid Gemini preflight input token count"):
        evaluate_smoke(transport, preflight={})
    assert len(curl.calls) == 5
    assert transport.usage()["attempts"] == 0


@pytest.mark.parametrize("version", [None, "unrelated-model", GENERATION_MODEL + "-image"])
def test_discovery_rejects_absent_or_unexpected_model_version(monkeypatch, version):
    def respond(url, payload):
        status, body = preflight_reply(url, payload)
        if url.endswith(":generateContent"):
            body["modelVersion"] = version
        return status, body

    curl = Curl(monkeypatch, respond)
    transport = GeminiHTTP(KEY, None, APPROVED_LIMITS, discover_generation_version=True)
    with pytest.raises(GenerationUnavailable):
        evaluate_smoke(transport, preflight={})
    assert transport.observed_generation_version is None
    assert len(curl.calls) == 8


@pytest.mark.parametrize(
    ("target", "check"),
    [
        ("TemporaryDirectory", "workspace"),
        ("VectorStore.__init__", "database"),
        ("VectorStore.publish", "corpus_publication"),
        ("VectorStore.candidates", "corpus_authorization"),
        ("VectorStore.next_indexed_evidence_id", "evidence_id"),
        ("SyntheticEgressPolicy.check_generation", "egress_policy"),
    ],
)
def test_cli_reports_local_failure_stage_without_dispatch(
    live_cli, monkeypatch, capsys, target, check
):
    def fail(*args, **kwargs):
        raise RuntimeError(f"Private local failure: {KEY}")

    monkeypatch.setattr(f"eka.evaluate_smoke.{target}", fail)
    curl = Curl(monkeypatch, preflight_reply)
    with pytest.raises(SystemExit) as exited:
        main()
    assert exited.value.code == 1
    assert not curl.calls
    captured = capsys.readouterr()
    assert captured.err == ""
    assert KEY not in captured.out
    result = json.loads(captured.out)
    assert result["status"] == "local_preparation_failed"
    assert result["preflight"] == {"local_check": check}
    assert result["usage"]["attempts"] == 0


def test_sandbox_cli_uses_placeholder_and_pins_proxy(live_cli, monkeypatch, capsys):
    key = SANDBOX_PLACEHOLDER_PREFIX + "synthetic_" + "x" * 24
    proxy = "http://gateway.docker.internal:8080"
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setenv("https_proxy", proxy)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr("eka.evaluate_smoke.getpass", lambda *_: pytest.fail("Unexpected prompt"))
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--sandbox-credential"])
    curl = Curl(monkeypatch, preflight_reply, expected_key=key)
    with pytest.raises(SystemExit) as exited:
        main()
    assert exited.value.code == 0
    output = capsys.readouterr()
    assert key not in output.out + output.err
    assert json.loads(output.out)["status"] == "passed"
    assert len(curl.calls) == 8
    for args in curl.commands:
        assert args[args.index("--proxy") + 1] == proxy
        assert args[args.index("--noproxy") + 1] == ""


@pytest.mark.parametrize("value", [None, "AQ." + "x" * 25, SANDBOX_PLACEHOLDER_PREFIX + "a\n"])
def test_sandbox_cli_fails_without_valid_placeholder(live_cli, monkeypatch, capsys, value):
    if value is None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GEMINI_API_KEY", value)
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--sandbox-credential"])
    curl = Curl(monkeypatch, preflight_reply)
    with pytest.raises(SystemExit) as exited:
        main()
    assert exited.value.code == 1 and not curl.calls
    captured = capsys.readouterr()
    assert "placeholder" in captured.err
    assert value is None or value not in captured.err


@pytest.mark.parametrize("proxy", ["", "http://other.internal:8080"])
def test_placeholder_requires_docker_gateway(monkeypatch, proxy):
    monkeypatch.setenv("https_proxy", proxy)
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    with pytest.raises(ValueError, match="^Docker sandbox HTTPS proxy is unavailable$"):
        GeminiHTTP(SANDBOX_PLACEHOLDER_PREFIX + "x" * 24, VERSION, LIMITS)


def test_placeholder_is_rejected_for_other_hosts(monkeypatch):
    curl = Curl(monkeypatch, preflight_reply)
    with pytest.raises(HostedFailure, match="^Hosted provider unavailable$"):
        _request(
            "https://example.invalid/v1beta/models/test",
            SANDBOX_PLACEHOLDER_PREFIX + "x",
            None,
            monotonic() + 5,
        )
    assert not curl.calls


@pytest.mark.parametrize(
    ("generation_seconds", "expected_status"), [(12, "passed"), (30, "timeout")]
)
def test_generation_deadline_and_stage_timings(
    live_cli, monkeypatch, capsys, generation_seconds, expected_status
):
    now = 100.0
    for module in ("eka.evaluate_smoke", "eka.gemini_http", "eka.hosted"):
        monkeypatch.setattr(f"{module}.monotonic", lambda: now)

    def respond(url, payload):
        nonlocal now
        if url.endswith(":generateContent"):
            now += generation_seconds
            if expected_status == "timeout":
                raise subprocess.TimeoutExpired(KEY, 30)
        else:
            now += 0.25 if url.endswith(":embedContent") else 1
        return preflight_reply(url, payload)

    curl = Curl(monkeypatch, respond)
    with pytest.raises(SystemExit) as exited:
        main()
    assert exited.value.code == (0 if expected_status == "passed" else 1)
    captured = capsys.readouterr()
    assert KEY not in captured.out + captured.err
    result = json.loads(captured.out)
    assert result["status"] == expected_status
    assert list(result["preflight"]["elapsed_ms"].values()) == [1000] * 5
    assert result["inference_elapsed_ms"] == {
        "RETRIEVAL_DOCUMENT": 250,
        "RETRIEVAL_QUERY": 250,
        "generation": generation_seconds * 1000,
    }
    assert len(curl.calls) == 8
    assert [float(args[args.index("--max-time") + 1]) for args in curl.commands] == [5] * 7 + [30]
    assert curl.reaped
    assert curl.killed == (expected_status == "timeout")


def test_embedding_cannot_use_generation_deadline(monkeypatch):
    curl = Curl(monkeypatch, preflight_reply)
    transport = GeminiHTTP(KEY, VERSION, LIMITS)
    with pytest.raises(HostedFailure, match="^Hosted provider limit$"):
        transport(DOCUMENT, timeout_seconds=30)
    assert not curl.calls
    assert transport.elapsed_ms() == {}


@pytest.mark.parametrize(
    ("extra", "expected_check"),
    [
        ({"thoughtSignature": "c3ludGhldGlj", "thought": False}, "passed"),
        ({"thoughtSignature": "not base64!"}, "thought_signature"),
        ({"thoughtSignature": ""}, "thought_signature"),
        ({"thought": True}, "content_part"),
        ({"functionCall": {"name": "synthetic"}}, "content_part"),
    ],
)
def test_generation_accepts_only_documented_opaque_metadata(monkeypatch, extra, expected_check):
    def respond(url, payload):
        status, body = reply(url, payload)
        if url.endswith(":generateContent"):
            body["candidates"][0]["content"]["parts"][0].update(extra)
        return status, body

    curl = Curl(monkeypatch, respond)
    transport = GeminiHTTP(KEY, VERSION, LIMITS)
    if expected_check == "passed":
        assert evaluate_smoke(transport)
        assert transport.generation_validation["signature_present"] is True
    else:
        with pytest.raises(GenerationUnavailable, match="^Generation provider failed$"):
            evaluate_smoke(transport)
    assert transport.generation_validation["check"] == expected_check
    assert "c3ludGhldGlj" not in repr(transport.generation_validation)
    assert len(curl.calls) == 3
