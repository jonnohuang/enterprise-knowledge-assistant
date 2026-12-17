"""Verify the final customer recording and Gemini rehearsal against the shared lease."""

import argparse
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from hashlib import sha256
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from scripts.customer_framework_check import OWNER_CASES, SITE, Checks
from scripts.framework_recovery_check import Failures
from src.eka import api, framework_recording
from src.eka.framework_pipeline import frame_json, strict_json
from src.eka.framework_recording import CONTINUATION_ROOT, CONTINUATION_SCOPE, _request
from src.eka.framework_recovery import FrameworkRecovery
from src.eka.knowledge import EMPLOYEE, ROUTINE, WIX


class ContinuationChecks(Checks):
    def __init__(self, release, indexes, evidence):
        super().__init__(CONTINUATION_ROOT / CONTINUATION_SCOPE.directory, release, evidence)
        self.indexes = indexes

    def query(self, *args, **kwargs):
        try:
            return super().query(*args, **kwargs)
        finally:
            # The ledger retains actual membership. Only the digest and size of
            # the eligible set belong in the redacted publication.
            if self.evidence and self.evidence[-1]["trace"]:
                trace = self.evidence[-1]["trace"]
                if "eligible_chunk_ids" in trace:
                    ids = trace.pop("eligible_chunk_ids")
                    trace["eligible_chunk_ids_sha256"] = sha256(
                        frame_json(ids).encode()
                    ).hexdigest()

    def reopen(self, client, result, headers, *, browser=False):
        assert result["status"] == "answered" and result["claims"] and result["evidence"]
        for item in result["evidence"]:
            path = "/demo/evidence/" + item["evidence_id"] if browser else item["url"]
            response = client.get(path, headers=headers)
            assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
            assert response.json()["evidence_id"] == item["evidence_id"]
            assert response.json()["excerpt"] == item["excerpt"]
        first = result["evidence"][0]
        return "/demo/evidence/" + first["evidence_id"] if browser else first["url"]

    def bearer(self):
        for profile, case in ((EMPLOYEE, "C06"), (WIX, "C10")):
            with self.app("bearer", profile) as (_, client, token):
                headers = {"Authorization": "Bearer " + token}
                calls = []
                with ExitStack() as patches:
                    Failures._instrument(self, patches, calls)
                    result = self.query(
                        f"final-bearer-{profile}",
                        client,
                        "/v1/query",
                        headers,
                        OWNER_CASES[case],
                        status=200,
                        stages=("embedding", "generation"),
                    )
                self.evidence[-1]["actual_methods"] = calls
                assert len(calls) == 7
                citation = self.reopen(client, result, headers)
                assert client.get(citation, headers=headers).json() == result["evidence"][0]
                foreign = WIX if profile == EMPLOYEE else EMPLOYEE
                assert (
                    client.get(citation, headers={**headers, "X-EKA-Profile": foreign}).status_code
                    == 404
                )
                denied = client.get("/v1/evidence/" + "0" * 64, headers=headers)
                assert denied.status_code == 404 and denied.headers["Cache-Control"] == "no-store"

    def fixture(self, url, encoded, deadline, flight):
        assert flight is _request.get()
        assert monotonic() < deadline <= flight.deadline
        with closing(sqlite3.connect(self.state / "development-usage.sqlite3")) as db:
            attempt = db.execute(
                "SELECT digest,admitted,started FROM framework_attempt WHERE attempt=?",
                (flight.attempt,),
            ).fetchone()
        assert attempt == (sha256(encoded.encode()).hexdigest(), 1, 1)
        wire = strict_json(encoded)
        if url.endswith(":embedContent"):
            assert wire["taskType"] == "RETRIEVAL_QUERY" and wire["outputDimensionality"] == 768
            assert wire["model"] == "models/gemini-embedding-001"
            assert wire["content"]["parts"] == [{"text": flight.evidence.question}]
            # A fixed nonzero fixture shaped like the reviewed index vectors.
            # It deliberately makes no claim about the semantic embedding.
            return 200, frame_json(
                {
                    "embedding": {"values": [1.0, *([0.0] * 767)]},
                    "usageMetadata": {"promptTokenCount": 10},
                }
            )
        assert url.endswith(f"/models/{ROUTINE}:generateContent")
        actual = strict_json(wire["contents"][0]["parts"][0]["text"])
        question, nodes = framework_recording.decode_payload(actual, WIX, customer=True)
        assert (question, nodes) == flight.rendered
        assert [node["id"] for node in nodes] == flight.evidence.trace["offered_ids"]
        assert wire["generationConfig"]["responseMimeType"] == "application/json"
        return 200, frame_json(
            {
                "modelVersion": ROUTINE,
                "usageMetadata": {
                    "promptTokenCount": 100,
                    "candidatesTokenCount": 5,
                    "totalTokenCount": 105,
                },
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {
                                    "text": frame_json(
                                        {"outcome": "insufficient", "claims": [], "message": ""}
                                    )
                                }
                            ]
                        },
                    }
                ],
            }
        )

    def browser_security(self):
        with self.app("browser") as (engine, client, token):
            profile = self.browser(WIX)
            question = OWNER_CASES["C10"]
            path = "/demo/query"
            assert (
                client.post("/demo/access", headers={**profile, "X-EKA-Access": token}).status_code
                == 200
            )
            self.grant(client, WIX)
            result = self.query(
                "final-browser-local-read",
                client,
                path,
                profile,
                question,
                status=200,
                stages=("embedding", "generation"),
            )
            citation = self.reopen(client, result, profile, browser=True)
            self.grant(client, WIX, False)
            # Local evidence is still readable within the authenticated current
            # profile. Provider dispatch independently needs consent.
            assert client.get(citation, headers=profile).status_code == 200
            self.query(
                "final-browser-revoked", client, path, profile, question, status=403, stages=()
            )
            self.grant(client, WIX)
            with engine.control.gate:
                engine.control.consent_until = 0
            self.query(
                "final-browser-expired", client, path, profile, question, status=403, stages=()
            )
            assert client.get(citation, headers=profile).status_code == 200
            assert client.get("/demo/usage", headers=self.browser(EMPLOYEE)).status_code == 200
            assert client.get(citation, headers=profile).status_code in (403, 404)
            assert client.get(citation, headers=self.browser(EMPLOYEE)).status_code == 404
            original_session = next(iter(client.cookies.jar))
            assert (
                client.post("/demo/access", headers={**profile, "X-EKA-Access": token}).status_code
                == 200
            )
            replacement = client.cookies.jar
            old_client_cookie = original_session.name + "=" + original_session.value
            client.cookies.clear()
            assert (
                client.get(citation, headers={**profile, "Cookie": old_client_cookie}).status_code
                == 403
            )
            assert not list(replacement)

    def gemini(self):
        import secrets

        from fastapi.testclient import TestClient

        from src.eka.api import DemoConfig, create_app

        active = {"kind": None}
        entered = Event()
        resume = Event()

        def exchange(url, encoded, deadline, flight):
            response = self.fixture(url, encoded, deadline, flight)
            if url.endswith(":generateContent") and active["kind"] == "revoked":
                entered.set()
                assert resume.wait(6)
            if url.endswith(":embedContent") and active["kind"] == "deadline":
                entered.set()
                assert resume.wait(8)
            return response

        engine = FrameworkRecovery(
            self.state,
            release=self.release,
            surface="browser",
            gemini_indexes=self.indexes,
            gemini_fixture=exchange,
        )
        token = secrets.token_urlsafe(32)
        question = OWNER_CASES["C10"]
        headers = self.browser(WIX)
        path = "/demo/query"
        try:
            app = create_app(
                DemoConfig("test", engine.database, "aster-operator", token), recovery=engine
            )
            with TestClient(app, base_url=SITE, client=("127.0.0.1", 50000)) as client:
                assert (
                    client.post(
                        "/demo/access", headers={**headers, "X-EKA-Access": token}
                    ).status_code
                    == 200
                )
                self.grant(client, WIX)
                result = self.query(
                    "gemini-fixture-round-trip",
                    client,
                    path,
                    headers,
                    question,
                    status=200,
                    stages=("embedding", "generation"),
                )
                assert result["status"] == "abstained"
                trace = self.evidence[-1]["trace"]
                assert trace["rendered_ids"] == trace["offered_ids"] and trace["offered_ids"]

                # Enter the non-network wire, revoke while generation is active,
                # and withhold the response while keeping its reported usage.
                active["kind"] = "revoked"
                with ThreadPoolExecutor(1) as worker:
                    future = worker.submit(
                        self.query,
                        "gemini-fixture-revoke-in-flight",
                        client,
                        path,
                        headers,
                        question,
                        status=403,
                        stages=("embedding", "generation"),
                    )
                    try:
                        assert entered.wait(6)
                        self.grant(client, WIX, False)
                    finally:
                        resume.set()
                    future.result(timeout=7)

                self.grant(client, WIX)
                active["kind"] = "deadline"
                entered.clear()
                resume.clear()
                with (
                    patch.object(api, "DEADLINE_SECONDS", 3),
                    patch.object(api, "MAX_ACTIVE", 1),
                    ThreadPoolExecutor(1) as worker,
                ):
                    future = worker.submit(
                        client.post, path, headers=headers, json={"question": question}
                    )
                    try:
                        assert entered.wait(2.5)
                        sleep(3.1)
                        assert not future.done()
                        self.query(
                            "gemini-fixture-active-worker",
                            client,
                            path,
                            headers,
                            question,
                            status=429,
                            stages=(),
                        )
                    finally:
                        resume.set()
                    assert future.result(timeout=5).status_code == 504
                with closing(engine.control.usage.connect()) as db:
                    stage = db.execute(
                        """SELECT q.status, a.stage, a.admitted, a.started, a.reported_input
                           FROM framework_query q JOIN framework_attempt a USING(request_id)
                           ORDER BY q.sequence DESC, a.attempt DESC LIMIT 1"""
                    ).fetchone()
                assert stage == (504, "embedding", 1, 1, 10)
                self.evidence.append({"case": "gemini-fixture-worker-deadline", "audit": stage})
        finally:
            engine.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("indexes", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    results = []
    with args.evidence.open("x") as stream:
        try:
            checks = ContinuationChecks(args.release, args.indexes, results)
            checks.bearer()
            checks.browser_security()
            checks.gemini()
        finally:
            json.dump(results, stream, indent=2)
            stream.write("\n")
    print(f"{len(results)} customer continuation checks passed")


if __name__ == "__main__":
    main()
