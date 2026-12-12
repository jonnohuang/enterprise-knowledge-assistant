"""Independent HTTP v1 client smoke against the running offline portfolio service."""

import json
import os
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from secrets import token_urlsafe
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = json.loads((Path(__file__).parent / "fixtures/http-v1-portfolio.json").read_text())


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def exchange(origin, path, token=None, payload=None):
    assert path.startswith("/") and not path.startswith("//")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()
    request = Request(origin + path, data=body, headers=headers)
    opener = build_opener(ProxyHandler({}), NoRedirects())
    try:
        response = opener.open(request, timeout=2)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.headers["Cache-Control"] == "no-store"
        return response.status, json.load(response)


@contextmanager
def server(database, principal, *, release=None):
    token = token_urlsafe(32)
    env = {
        **os.environ,
        "EKA_MODE": "test",
        "EKA_PROVIDER": "offline",
        "EKA_PORTFOLIO_DEMO": "1",
        "EKA_BROWSER_SESSIONS": "0",
        "EKA_DATABASE": str(database),
        "EKA_PORTFOLIO_RELEASE": str(release) if release else "",
        "EKA_DEMO_PRINCIPAL": principal,
        "EKA_DEMO_TOKEN": token,
        "GEMINI_API_KEY": "",
    }
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        command = [
            sys.executable,
            "-m",
            "src.eka.demo",
            "serve",
            "--listener-fd",
            str(listener.fileno()),
        ]
        with subprocess.Popen(
            command,
            cwd=ROOT,
            env=env,
            pass_fds=(listener.fileno(),),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as process:
            try:
                origin = f"http://127.0.0.1:{port}"
                deadline = monotonic() + 8
                while process.poll() is None and monotonic() < deadline:
                    try:
                        if exchange(origin, "/readyz") == (200, {"status": "ready"}):
                            break
                    except URLError, TimeoutError:
                        pass
                    sleep(0.05)
                else:
                    raise AssertionError("Offline EKA failed startup readiness")
                yield origin, token
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)


def safe_error(response, expected):
    status, body = response
    assert status == expected["status"]
    assert set(body) == {"request_id", "error"}
    assert UUID(body["request_id"]).version == 4
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == expected["code"]
    assert body["error"]["message"]
    return body["error"]


def test_independent_consumer_against_running_service(tmp_path):
    database = tmp_path / "portfolio.db"
    subprocess.run(
        [sys.executable, "-m", "src.eka.demo", "build-portfolio-snapshot", str(database)],
        cwd=ROOT,
        check=True,
        timeout=15,
    )
    restricted = FIXTURES["restricted"]
    with server(database, restricted["principal_with_access"]) as (origin, token):
        status, answer = exchange(origin, "/v1/query", token, restricted["request"])
        assert status == 200 and answer["status"] == "answered"
        prior_citation = answer["evidence"][0]["url"]
        assert exchange(origin, prior_citation, token) == (200, answer["evidence"][0])

    with server(database, restricted["principal_without_access"]) as (origin, token):
        assert exchange(origin, "/healthz") == (200, {"status": "alive"})
        assert exchange(origin, "/readyz") == (200, {"status": "ready"})
        for scenario in ("wix", "ibm"):
            case = FIXTURES[scenario]
            status, answer = exchange(origin, "/v1/query", token, case["request"])
            assert (
                status == 200
                and answer["status"] == "answered"
                and answer["abstention_reason"] is None
            )
            assert UUID(answer["request_id"]).version == 4
            assert sorted(item["document_id"] for item in answer["evidence"]) == case["documents"]
            sources = {item["evidence_id"]: item for item in answer["evidence"]}
            assert set(sources) == {
                key for claim in answer["claims"] for key in claim["evidence_ids"]
            }
            for claim in answer["claims"]:
                for key in claim["evidence_ids"]:
                    evidence = sources[key]
                    assert claim["text"] == evidence["excerpt"]
                    cite = FIXTURES["citation"]
                    path = cite["path"].format(evidence_id=key)
                    assert evidence["url"] == path
                    assert exchange(origin, path, token) == (cite["status"], evidence)
                    safe_error(exchange(origin, path), FIXTURES["unauthenticated"])
        case = FIXTURES["abstention"]
        status, answer = exchange(origin, "/v1/query", token, case["request"])
        assert status == 200 and UUID(answer.pop("request_id")).version == 4
        assert answer == case["response"]
        denied = safe_error(exchange(origin, prior_citation, token), restricted["response"])
        missing = safe_error(
            exchange(origin, "/v1/evidence/" + "0" * 64, token), restricted["response"]
        )
        assert denied == missing
        safe_error(
            exchange(origin, "/v1/query", None, case["request"]), FIXTURES["unauthenticated"]
        )
        safety = FIXTURES["safety"]
        error = safe_error(
            exchange(origin, "/v1/query", token, safety["request"]), safety["response"]
        )
        assert "synthetic@example.test" not in error["message"]
