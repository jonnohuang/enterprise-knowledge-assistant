"""One real-deadline barrier and one contention probe using the existing B ledger."""

import argparse
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from time import monotonic
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.eka.api import DEADLINE_SECONDS, DemoConfig, LocalHTTPBoundary, create_app
from src.eka.framework_recording import RecordingTransport, _request
from src.eka.framework_recovery import QUESTION, FrameworkRecovery


def check(state):
    token = secrets.token_urlsafe(32)
    headers = {"Authorization": f"Bearer {token}"}
    engine = FrameworkRecovery(state, surface="bearer")
    try:
        return exercise(engine, token, headers)
    finally:
        engine.close()


def exercise(engine, token, headers):
    with closing(engine.control.usage.connect()) as db:
        before = db.execute("SELECT COUNT(*) FROM framework_query").fetchone()[0]
        counts = db.execute("SELECT COUNT(*), SUM(started) FROM framework_attempt").fetchone()
        assert (before, counts) == (40, (44, 42)), (before, counts)

    config = DemoConfig("test", engine.database, "aster-operator", token)
    app = create_app(config, recovery=engine)
    entered, resume, worker_exit = Event(), Event(), Event()
    observed = {}
    respond = RecordingTransport._respond
    query = engine.query

    def hold_embedding(url, encoded):
        assert url.endswith(":embedContent") and not entered.is_set()
        flight = _request.get()
        observed.update(deadline=flight.deadline, entered=monotonic(), request=flight.request_id)
        entered.set()
        if not resume.wait(DEADLINE_SECONDS + 6):
            raise TimeoutError("Test barrier was not released")
        return respond(url, encoded)

    def observe_worker(principal, question, firmware, request_id, deadline, **kwargs):
        try:
            return query(principal, question, firmware, request_id, deadline, **kwargs)
        finally:
            if request_id == observed.get("request"):
                observed["worker_exit"] = monotonic()
                worker_exit.set()

    with (
        TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client,
        ThreadPoolExecutor(2) as pool,
        patch.object(RecordingTransport, "_respond", staticmethod(hold_embedding)),
        patch.object(engine, "query", observe_worker),
    ):
        assert client.get("/readyz").status_code == 200
        boundary = app.middleware_stack
        while not isinstance(boundary, LocalHTTPBoundary):
            boundary = boundary.app

        def post():
            return client.post("/v1/query", json={"question": QUESTION}, headers=headers)

        first = pool.submit(post)
        try:
            assert entered.wait(4)
            active_before = boundary.active
            assert active_before == 1
            until_crossing = observed["deadline"] + 0.075 - monotonic()
            assert 0 < until_crossing <= DEADLINE_SECONDS + 0.075
            assert not worker_exit.wait(until_crossing)
            observed["crossed"] = monotonic()
            active_crossed = boundary.active
            assert observed["crossed"] >= observed["deadline"]
            assert active_crossed == 1 and not first.done()
            competing = pool.submit(post).result(timeout=3)
            observed["contention_result"] = monotonic()
            assert competing.status_code == 429 and competing.headers["Cache-Control"] == "no-store"
            active_after_contention = boundary.active
            assert active_after_contention == 1 and not worker_exit.is_set()
            with closing(engine.control.usage.connect()) as db:
                pending = db.execute(
                    """SELECT stage, admitted, started, reported_input
                    FROM framework_attempt WHERE request_id=?""",
                    (observed["request"],),
                ).fetchall()
                assert pending == [("embedding", 1, 1, None)], pending
        finally:
            observed["released"] = monotonic()
            resume.set()

        result = first.result(timeout=3)
        observed["response"] = monotonic()
        assert result.status_code == 504 and result.headers["Cache-Control"] == "no-store"
        assert (
            result.json()["error"]["code"] == "deadline_exceeded" and "claims" not in result.json()
        )
        assert worker_exit.is_set() and boundary.active == 0
        assert 0 <= observed["worker_exit"] - observed["released"] < 3

    with closing(engine.control.usage.connect()) as db:
        requests = db.execute(
            """SELECT sequence,status FROM framework_query
            WHERE sequence>? ORDER BY sequence""",
            (before,),
        ).fetchall()
        assert requests == [(41, 504), (42, 429)], requests
        attempts = db.execute(
            """SELECT q.sequence,a.stage,a.admitted,a.started,a.reported_input,
                a.reported_output,d.outcome
            FROM framework_attempt a JOIN framework_query q USING(request_id)
            JOIN development_attempt d ON d.id=a.attempt WHERE q.sequence>?""",
            (before,),
        ).fetchall()
        assert len(attempts) == 1 and attempts[0][:4] == (41, "embedding", 1, 1)
        assert attempts[0][4] > 0 and attempts[0][5:] == (0, "timeout"), attempts
    return {
        "absolute_deadline_seconds": DEADLINE_SECONDS,
        "seconds_relative_to_deadline": {
            key: round(observed[key] - observed["deadline"], 6)
            for key in (
                "entered",
                "crossed",
                "contention_result",
                "released",
                "worker_exit",
                "response",
            )
        },
        "active_request_slots": {
            "before_deadline": active_before,
            "after_deadline": active_crossed,
            "after_competing_denial": active_after_contention,
            "after_exit": boundary.active,
        },
        "statuses": {"deadline_request": 504, "competing_request": 429},
        "reservation_settlement": {
            "query_sequence": 41,
            "embedding_starts": 1,
            "generation_starts": 0,
            "settled_attempt_rows": len(attempts),
            "recorded_input_tokens": attempts[0][4],
            "recorded_output_tokens": attempts[0][5],
            "transport_outcome": attempts[0][6],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    if args.result.exists():
        parser.error("Preserve the existing first-pass result")
    result = check(args.state)
    with args.result.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
