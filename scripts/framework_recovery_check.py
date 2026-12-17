"""Run bounded recording security checks against the normal FastAPI factory."""

import argparse
import json
import secrets
import sqlite3
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from threading import Barrier, Event
from time import monotonic
from unittest.mock import patch

from fastapi.testclient import TestClient
from llama_index.core.query_engine import RetrieverQueryEngine
from llama_index.core.response_synthesizers import SimpleSummarize
from llama_index.core.retrievers import QueryFusionRetriever

from src.eka import api, development, gemini_http, knowledge, local_rag, query, retrieval
from src.eka.api import DemoConfig, create_app
from src.eka.framework_pipeline import ApplicabilityFilter, IndexArm, StructuredBridge
from src.eka.framework_recording import MAX_QUERIES, RecordingTransport, _request
from src.eka.framework_recovery import QUESTION, FrameworkRecovery

SITE = "http://127.0.0.1"
BROWSER = {"Origin": SITE, "X-EKA-Demo": "browser"}
QUERY = {"question": QUESTION}


class Failures:
    def __init__(self, state):
        self.state = state
        self.trace = []
        self.cases = []

    @contextmanager
    def app(self, surface):
        recovery = FrameworkRecovery(self.state, surface=surface)
        token = secrets.token_urlsafe(32)
        config = DemoConfig("test", recovery.database, "aster-operator", token)
        client = TestClient(
            create_app(config, recovery=recovery), base_url=SITE, client=("127.0.0.1", 50000)
        )
        try:
            assert client.get("/readyz").status_code == 200
            yield recovery, client, token
        finally:
            client.close()
            recovery.close()

    def count(self, recovery):
        with closing(recovery.control.usage.connect()) as db:
            return db.execute("SELECT COUNT(*) FROM framework_query").fetchone()[0]

    def outcome(self, label, recovery, status, reserved, wires, invoke):
        before = self.count(recovery)
        response = invoke()
        assert response.status_code == status, (label, response.status_code)
        assert response.headers["Cache-Control"] == "no-store"
        self.check_counts(label, recovery, before, 1, reserved, wires)
        return response

    def check_counts(self, label, recovery, before, queries, reserved, wires):
        with closing(recovery.control.usage.connect()) as db:
            rows = db.execute(
                "SELECT sequence,status,trace FROM framework_query WHERE sequence>? ORDER BY sequence",
                (before,),
            ).fetchall()
            counts = db.execute(
                """SELECT COUNT(*), coalesce(SUM(a.started), 0)
                FROM framework_attempt a JOIN framework_query q USING(request_id)
                WHERE q.sequence>?""",
                (before,),
            ).fetchone()
        assert len(rows) == queries and counts == (reserved, wires), (label, rows, counts)
        self.cases.append(
            {
                "case": label,
                "sequences": [row[0] for row in rows],
                "statuses": [row[1] for row in rows],
                "reservations": reserved,
                "wires": wires,
            }
        )

    def _instrument(self, patches, calls):
        def trap(*_, **__):
            raise AssertionError("Superseded routing, ranking, packing or live transport invoked")

        for owner, names in (
            (knowledge.KnowledgeEngine, ("query",)),
            (local_rag.LocalRAG, ("answer",)),
            (query.QueryService, ("run", "answer_from_snapshot")),
            (retrieval.VectorStore, ("comparison_snapshot", "search_snapshot")),
            (retrieval, ("_fuse",)),
            (knowledge, ("_rank_and_route", "_evidence_context")),
            (local_rag, ("_rank", "_pack")),
            (development, ("_request",)),
            (gemini_http, ("_request",)),
        ):
            for name in names:
                if hasattr(owner, name):
                    patches.enter_context(patch.object(owner, name, trap))
        for owner, name in (
            (IndexArm, "_retrieve"),
            (QueryFusionRetriever, "_reciprocal_rerank_fusion"),
            (ApplicabilityFilter, "_postprocess_nodes"),
            (RetrieverQueryEngine, "_query"),
            (SimpleSummarize, "get_response"),
            (StructuredBridge, "complete"),
        ):
            original = getattr(owner, name)
            method = f"{original.__module__}.{original.__qualname__}"

            def observe(*args, _original=original, _method=method, **kwargs):
                calls.append(_method)
                return _original(*args, **kwargs)

            patches.enter_context(patch.object(owner, name, observe))

    def successes(self):
        for surface in ("bearer", "browser"):
            with self.app(surface) as (engine, client, token), ExitStack() as patches:
                calls = []
                self._instrument(patches, calls)
                if surface == "browser":
                    self._sign_in(client, token)
                    self._consent(client, True)
                    path, headers = "/demo/query", BROWSER
                else:
                    path, headers = "/v1/query", self._bearer(token)
                response = self.outcome(
                    surface + "-legacy-traps",
                    engine,
                    200,
                    2,
                    2,
                    lambda: client.post(path, json=QUERY, headers=headers),
                ).json()
                assert response["status"] == "answered" and len(response["claims"]) == 2
                assert len(calls) == 7, calls
                self.trace.append({"surface": surface, "actual_methods": calls})
                for row in response["evidence"]:
                    url = (
                        row["url"].replace("/v1/", "/demo/") if surface == "browser" else row["url"]
                    )
                    evidence = client.get(url, headers=headers)
                    assert evidence.status_code == 200 and evidence.json() == row
                    assert evidence.headers["Cache-Control"] == "no-store"
                bad = client.get(url.rsplit("/", 1)[0] + "/" + "f" * 64, headers=headers)
                bad_format = client.get(url.rsplit("/", 1)[0] + "/missing", headers=headers)
                assert bad.status_code == bad_format.status_code == 404
                assert bad.json()["error"] == bad_format.json()["error"]
                assert (
                    bad.headers["Cache-Control"]
                    == bad_format.headers["Cache-Control"]
                    == "no-store"
                )

    @staticmethod
    def _bearer(token):
        return {"Authorization": "Bearer " + token}

    @staticmethod
    def _sign_in(client, token):
        assert (
            client.post("/demo/access", headers={**BROWSER, "X-EKA-Access": token}).status_code
            == 200
        )

    @staticmethod
    def _consent(client, grant):
        response = client.post("/demo/consent", params={"grant": grant}, headers=BROWSER)
        assert response.status_code == 200 and response.json()["consent"] is grant

    def denied(self):
        with self.app("browser") as (engine, client, token):

            def post():
                return client.post("/demo/query", json=QUERY, headers=BROWSER)

            self.outcome("missing-session", engine, 401, 0, 0, post)
            self._sign_in(client, token)
            self.outcome("missing-consent", engine, 403, 0, 0, post)
            self._consent(client, True)
            self.outcome(
                "private-bearer-denied",
                engine,
                403,
                0,
                0,
                lambda: client.post("/v1/query", json=QUERY, headers=self._bearer(token)),
            )
            self.outcome(
                "cross-origin",
                engine,
                403,
                0,
                0,
                lambda: client.post(
                    "/demo/query",
                    json=QUERY,
                    headers={**BROWSER, "Origin": "http://untrusted.invalid"},
                ),
            )
            self.outcome(
                "out-of-scope",
                engine,
                403,
                0,
                0,
                lambda: client.post(
                    "/demo/query",
                    json={"question": "Which badge owner is enrolled?"},
                    headers=BROWSER,
                ),
            )
            with engine.control.gate:
                engine.control.consent_until = 0
            self.outcome("expired-consent", engine, 403, 0, 0, post)
            self._consent(client, True)
            self._consent(client, False)
            self.outcome("revoked-consent", engine, 403, 0, 0, post)
            self._consent(client, True)
            self._sign_in(client, token)
            self.outcome("replacement-session", engine, 403, 0, 0, post)

    def revoke_race(self, phase):
        with self.app("browser") as (engine, client, token), ExitStack() as patches:
            self._sign_in(client, token)
            self._consent(client, True)
            arrived, release = Event(), Event()

            def wait():
                arrived.set()
                assert release.wait(4)

            reserve = engine.control.usage.reserve
            respond = RecordingTransport._respond
            execute = engine.query

            def at_reservation(*args, **kwargs):
                if phase == "before-reservation":
                    wait()
                attempt = reserve(*args, **kwargs)
                if phase == "reserved-not-admitted":
                    wait()
                return attempt

            def at_wire(url, encoded):
                if url.endswith(phase):
                    wait()
                return respond(url, encoded)

            def at_publication(*args, **kwargs):
                answer = execute(*args, **kwargs)
                wait()
                return answer

            reserved, wires = {
                "before-reservation": (0, 0),
                "reserved-not-admitted": (1, 0),
                "embedContent": (1, 1),
                "generateContent": (2, 2),
                "before-publication": (2, 2),
            }[phase]
            if phase in ("before-reservation", "reserved-not-admitted"):
                patches.enter_context(patch.object(engine.control.usage, "reserve", at_reservation))
            elif phase == "before-publication":
                patches.enter_context(patch.object(engine, "query", at_publication))
            else:
                patches.enter_context(
                    patch.object(RecordingTransport, "_respond", staticmethod(at_wire))
                )

            def invoke():
                with ThreadPoolExecutor(1) as pool:
                    future = pool.submit(client.post, "/demo/query", json=QUERY, headers=BROWSER)
                    try:
                        assert arrived.wait(4), phase
                        self._consent(client, False)
                    finally:
                        release.set()
                    return future.result(timeout=5)

            self.outcome("revocation-" + phase, engine, 403, reserved, wires, invoke)

    def wire_failures(self):
        with self.app("bearer") as (engine, client, token):
            headers = self._bearer(token)

            def post():
                return client.post("/v1/query", json=QUERY, headers=headers)

            original = RecordingTransport._respond
            for remaining in (0, 1):
                with closing(engine.control.usage.connect()) as db:
                    consumed = db.execute("SELECT COUNT(*) FROM framework_attempt").fetchone()[0]
                with patch.object(engine.control.usage, "attempt_limit", consumed + remaining):
                    self.outcome(f"quota-{remaining}", engine, 429, 0, 0, post)
            with patch.object(engine.transport, "validate_dispatch", None):
                assert client.get("/readyz").status_code == 403
                self.outcome("missing-final-validator", engine, 403, 0, 0, post)
            with patch.object(api, "DEADLINE_SECONDS", 0):
                self.outcome("deadline-before-dispatch", engine, 504, 0, 0, post)

            def malformed(url, encoded):
                status, raw = original(url, encoded)
                if url.endswith(":generateContent"):
                    body = json.loads(raw)
                    part = body["candidates"][0]["content"]["parts"][0]
                    draft = json.loads(part["text"])
                    draft["claims"][0]["segment_id"] = "f" * 64
                    part["text"] = json.dumps(draft)
                    return status, json.dumps(body)
                return status, raw

            with patch.object(RecordingTransport, "_respond", staticmethod(malformed)):
                response = self.outcome("forged-generation-citation", engine, 200, 2, 2, post)
                assert (
                    response.json()["status"] == "abstained" and response.json()["evidence"] == []
                )

            def bad_schema(url, encoded):
                status, raw = original(url, encoded)
                if url.endswith(":generateContent"):
                    body = json.loads(raw)
                    body["candidates"][0]["content"]["parts"][0]["text"] = '{"outcome":"answered"}'
                    return status, json.dumps(body)
                return status, raw

            with patch.object(RecordingTransport, "_respond", staticmethod(bad_schema)):
                self.outcome("invalid-generation-schema", engine, 502, 2, 2, post)

            expired = Event()

            def late(url, encoded):
                result = original(url, encoded)
                if url.endswith(":generateContent"):
                    expired.set()
                return result

            with (
                patch.object(RecordingTransport, "_respond", staticmethod(late)),
                patch.object(
                    development, "monotonic", lambda: monotonic() + (16 if expired.is_set() else 0)
                ),
            ):
                self.outcome("late-recorded-response", engine, 504, 2, 2, post)
            with closing(engine.control.usage.connect()) as db:
                assert db.execute(
                    "SELECT reported_output FROM framework_attempt ORDER BY attempt DESC LIMIT 1"
                ).fetchone() == (40,)

            complete = StructuredBridge.complete

            def clipped(bridge, prompt, **kwargs):
                return complete(bridge, prompt[:-1], **kwargs)

            with patch.object(StructuredBridge, "complete", clipped):
                self.outcome("clipped-render-no-generation", engine, 502, 1, 1, post)

            def twice(bridge, prompt, **kwargs):
                complete(bridge, prompt, **kwargs)
                return complete(bridge, prompt, **kwargs)

            with patch.object(StructuredBridge, "complete", twice):
                self.outcome("extra-generation-attempt-denied", engine, 403, 2, 2, post)

            # Both requests pass preflight against the real counter before a tighter one-slot cap.
            # A barrier prevents the order of arrival from affecting the assertion.
            arrive = Event()
            release = Event()
            with closing(engine.control.usage.connect()) as db:
                consumed = db.execute("SELECT COUNT(*) FROM framework_attempt").fetchone()[0]
            original_admission = engine.control.admission

            def tighten():
                engine.control.usage.attempt_limit = consumed + 1

            preflight = Barrier(2, action=tighten, timeout=4)

            def admission(*args, **kwargs):
                value = original_admission(*args, **kwargs)
                preflight.wait()
                return value

            def reserved_first(url, encoded):
                assert _request.get().stage == "embedding"
                arrive.set()
                assert release.wait(4)
                return original(url, encoded)

            before = self.count(engine)
            with (
                patch.object(RecordingTransport, "_respond", staticmethod(reserved_first)),
                patch.object(engine.control.usage, "attempt_limit", consumed + 2),
                patch.object(engine.control, "admission", admission),
                ThreadPoolExecutor(2) as pool,
            ):
                pending = (pool.submit(post), pool.submit(post))
                try:
                    assert arrive.wait(4)
                    complete, _ = wait(pending, timeout=4, return_when=FIRST_COMPLETED)
                    assert len(complete) == 1 and next(iter(complete)).result().status_code == 429
                finally:
                    release.set()
                assert [future.result(timeout=5).status_code for future in pending] == [429, 429]
            self.check_counts("concurrent-last-reservation", engine, before, 2, 1, 1)

    def unknown_settlement(self):
        with self.app("bearer") as (engine, client, token):
            record = RecordingTransport._respond

            def omit_usage(url, encoded):
                status, raw = record(url, encoded)
                if url.endswith(":generateContent"):
                    body = json.loads(raw)
                    del body["usageMetadata"]
                    return status, json.dumps(body)
                return status, raw

            with patch.object(RecordingTransport, "_respond", staticmethod(omit_usage)):
                self.outcome(
                    "missing-usage-retains-reservation",
                    engine,
                    502,
                    2,
                    2,
                    lambda: client.post("/v1/query", json=QUERY, headers=self._bearer(token)),
                )
            with closing(engine.control.usage.connect()) as db:
                assert db.execute("""SELECT admitted,started,reported_input,reported_output,output_hold
                    FROM framework_attempt ORDER BY attempt DESC LIMIT 1""").fetchone() == (
                    1,
                    1,
                    None,
                    None,
                    65536,
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--final",
        action="store_true",
        help="Recheck permits, races and missing usage after the full suite",
    )
    args = parser.parse_args()
    # This is an explicit recording suite. It never creates or replaces its shared ledger.
    if args.report.exists() or not (args.state / "development-usage.sqlite3").is_file():
        parser.error("Provide the existing recording-suite ledger and a new report path")
    required = 8 if args.final else 27
    with closing(sqlite3.connect(args.state / "development-usage.sqlite3")) as db:
        if (
            db.execute("SELECT COUNT(*) FROM framework_query").fetchone()[0] + required
            > MAX_QUERIES
        ):
            parser.error(f"Fewer than {required} recovery requests remain")
    suite = Failures(args.state)
    try:
        suite.successes()
        if not args.final:
            suite.denied()
        for phase in (
            "before-reservation",
            "reserved-not-admitted",
            "embedContent",
            "generateContent",
            "before-publication",
        ):
            suite.revoke_race(phase)
        if not args.final:
            suite.wire_failures()
        suite.unknown_settlement()
    finally:
        with args.report.open("x", encoding="utf-8") as report:
            json.dump({"actual_stage_calls": suite.trace, "cases": suite.cases}, report, indent=2)
            report.write("\n")


if __name__ == "__main__":
    main()
