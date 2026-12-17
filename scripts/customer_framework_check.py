"""Run the bounded customer recording contract against the real application factory."""

import argparse
import json
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from threading import Event
from unittest.mock import patch

from fastapi.testclient import TestClient
from llama_index.core.llms import LLM

from scripts.framework_recovery_check import Failures
from src.eka import (
    framework_recording,
)
from src.eka.api import DemoConfig, create_app
from src.eka.embeddings import OfflineEmbedding
from src.eka.framework_pipeline import frame_json
from src.eka.framework_recovery import FrameworkRecovery
from src.eka.knowledge import EMPLOYEE, WIX

ROOT = Path(__file__).resolve().parents[1]
SITE = "http://127.0.0.1"
OWNER_CASES = {
    row["id"]: row["question"]
    for row in json.loads((ROOT / "evaluation/p2-c/owner-cases.json").read_text())
}


class Checks:
    def __init__(self, state, release, evidence):
        self.state = state
        self.release = release
        self.evidence = evidence

    @contextmanager
    def app(self, surface, profile=EMPLOYEE):
        engine = FrameworkRecovery(
            self.state, release=self.release, surface=surface, bearer_profile=profile
        )
        token = secrets.token_urlsafe(32)
        app = create_app(
            DemoConfig("test", engine.database, "aster-operator", token), recovery=engine
        )
        try:
            with TestClient(app, base_url=SITE, client=("127.0.0.1", 50000)) as client:
                assert client.get("/readyz").status_code == 200
                yield engine, client, token
        finally:
            engine.close()

    def query(self, case, client, path, headers, question, *, status, stages, extra=None):
        body = {"question": question, **(extra or {})}
        response = client.post(path, json=body, headers=headers)
        with closing(sqlite3.connect(self.state / "development-usage.sqlite3")) as db:
            row = db.execute(
                "SELECT sequence,request_id,status,trace FROM framework_query ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            attempts = db.execute(
                "SELECT stage,started FROM framework_attempt WHERE request_id=? ORDER BY attempt",
                (row[1],),
            ).fetchall()
        assert row[2] == response.status_code
        self.evidence.append(
            {
                "case": case,
                "sequence": row[0],
                "status": row[2],
                "attempts": attempts,
                "trace": json.loads(row[3]) if row[3] else None,
            }
        )
        assert response.status_code == status and response.headers["Cache-Control"] == "no-store", (
            case,
            response.status_code,
        )
        assert attempts == [(stage, 1) for stage in stages], (case, attempts)
        return response.json()

    @staticmethod
    def browser(profile):
        return {"X-EKA-Demo": "browser", "Origin": SITE, "X-EKA-Profile": profile}

    def grant(self, client, profile, value=True):
        response = client.post(
            "/demo/consent", params={"grant": value}, headers=self.browser(profile)
        )
        assert response.status_code == 200 and response.json()["consent"] is value

    def browser_contract(self):
        employee = self.browser(EMPLOYEE)
        wix = self.browser(WIX)
        path = "/demo/query"
        pair = ("embedding", "generation")
        employee_question, wix_question = OWNER_CASES["C06"], OWNER_CASES["C10"]
        with self.app("browser") as (engine, client, token):
            self.query(
                "unsigned-browser", client, path, employee, employee_question, status=401, stages=()
            )
            assert (
                client.post("/demo/access", headers={**employee, "X-EKA-Access": token}).status_code
                == 200
            )
            self.query(
                "ungranted-employee",
                client,
                path,
                employee,
                employee_question,
                status=403,
                stages=(),
            )
            self.grant(client, EMPLOYEE)
            observed = []
            with ExitStack() as patches:
                Failures._instrument(self, patches, observed)
                original_predict = LLM.predict

                def predict(*args, **kwargs):
                    observed.append("llama_index.core.llms.llm.LLM.predict")
                    return original_predict(*args, **kwargs)

                patches.enter_context(patch.object(LLM, "predict", predict))
                result = self.query(
                    "browser-employee-C06",
                    client,
                    path,
                    employee,
                    employee_question,
                    status=200,
                    stages=pair,
                )
            self.evidence[-1]["actual_methods"] = observed
            assert (
                len(observed) == 8
                and result["status"] == "answered"
                and result["outcome"] == "partial"
            )
            evidence_id = result["evidence"][0]["evidence_id"]
            link = "/demo/evidence/" + evidence_id
            item = client.get(link, headers=employee)
            assert item.status_code == 200 and item.json()["source_revision"]
            assert item.headers["Cache-Control"] == "no-store"
            switch = client.get("/demo/usage", headers=wix)
            assert switch.json()["consent"] is False
            foreign = client.get(link, headers=wix)
            missing = client.get("/demo/evidence/" + "f" * 64, headers=wix)
            assert (
                foreign.status_code == missing.status_code == 404
                and foreign.json()["error"] == missing.json()["error"]
            )
            self.query(
                "profile-switch-requires-grant",
                client,
                path,
                wix,
                wix_question,
                status=403,
                stages=(),
            )
            self.grant(client, WIX)
            for index in (1, 2):
                result = self.query(
                    f"browser-wix-reused-consent-{index}",
                    client,
                    path,
                    wix,
                    wix_question,
                    status=200,
                    stages=pair,
                )
                assert result["outcome"] == "partial" and result["claims"]
            self.query(
                "private-browser-denies-v1",
                client,
                "/v1/query",
                {"Authorization": "Bearer " + token},
                wix_question,
                status=403,
                stages=(),
            )
            self.grant(client, WIX, False)
            self.query("revoked-wix", client, path, wix, wix_question, status=403, stages=())
            self.grant(client, WIX)
            with engine.control.gate:
                engine.control.consent_until = 0
            self.query("expired-wix", client, path, wix, wix_question, status=403, stages=())
            self.grant(client, WIX)
            self.switch_during_recording(client, wix_question)

    def switch_during_recording(self, client, question):
        recorded, resume = Event(), Event()
        call = framework_recording.RecordingTransport._respond_customer

        def responder(transport, url, encoded):
            assert url.endswith(":embedContent")
            recorded.set()
            assert resume.wait(8)
            return call(transport, url, encoded)

        with (
            patch.object(framework_recording.RecordingTransport, "_respond_customer", responder),
            ThreadPoolExecutor(1) as worker,
        ):
            future = worker.submit(
                self.query,
                "switch-while-embedding",
                client,
                "/demo/query",
                self.browser(WIX),
                question,
                status=403,
                stages=("embedding",),
            )
            try:
                assert recorded.wait(8)
                switched = client.get("/demo/usage", headers=self.browser(EMPLOYEE))
                assert switched.status_code == 200 and switched.json()["consent"] is False
            finally:
                resume.set()
            future.result(timeout=8)

    def bearer_contract(self):
        question = OWNER_CASES["C10"]
        path = "/v1/query"
        pair = ("embedding", "generation")
        with self.app("bearer", WIX) as (engine, client, token):
            auth = {"Authorization": "Bearer " + token}
            self.query(
                "bearer-profile-header-cannot-widen",
                client,
                path,
                {**auth, "X-EKA-Profile": EMPLOYEE},
                question,
                status=403,
                stages=(),
            )
            self.query(
                "caller-principal-rejected",
                client,
                path,
                auth,
                question,
                status=422,
                stages=(),
                extra={"principal": "aster-escalation"},
            )
            self.query(
                "provider-question-bound",
                client,
                path,
                auth,
                "visitor " * 75,
                status=422,
                stages=(),
            )
            observed = []
            with ExitStack() as patches:
                Failures._instrument(self, patches, observed)
                response = self.query(
                    "bearer-wix-C10", client, path, auth, question, status=200, stages=pair
                )
            self.evidence[-1]["actual_methods"] = observed
            assert (
                len(observed) == 7
                and response["status"] == "answered"
                and response["abstention_reason"] is None
            )
            for row in response["evidence"]:
                citation = client.get(row["url"], headers=auth)
                assert citation.status_code == 200 and citation.json() == row
            for slots in (0, 1):
                with closing(engine.control.usage.connect()) as db:
                    used = db.execute("SELECT COUNT(*) FROM framework_attempt").fetchone()[0]
                with patch.object(engine.control.usage, "attempt_limit", used + slots):
                    self.query(
                        f"quota-{slots}", client, path, auth, question, status=429, stages=()
                    )
            with patch.object(framework_recording, "REQUEST_BYTES", 1000):
                result = self.query(
                    "wire-overflow", client, path, auth, question, status=200, stages=("embedding",)
                )
                assert not result["claims"] and self.evidence[-1]["trace"]["context_overflow"]
            self.forged_wire(client, path, auth, question)
            self.neutral_adapter(engine, client, path, auth, question)

    def forged_wire(self, client, path, auth, question):
        original = framework_recording.RecordingTransport._respond_customer

        def forged(transport, url, encoded):
            status, raw = original(transport, url, encoded)
            if url.endswith(":embedContent"):
                return status, raw
            body = json.loads(raw)
            wire = json.loads(encoded)
            context = json.loads(wire["contents"][0]["parts"][0]["text"])
            expected = framework_recording._request.get().rendered
            assert framework_recording.decode_payload(context, WIX, customer=True) == expected
            content = body["candidates"][0]["content"]["parts"][0]
            draft = json.loads(content["text"])
            draft["claims"][0]["segment_id"] = "0" * 64
            content["text"] = frame_json(draft)
            return status, frame_json(body)

        with patch.object(framework_recording.RecordingTransport, "_respond_customer", forged):
            result = self.query(
                "unoffered-citation",
                client,
                path,
                auth,
                question,
                status=200,
                stages=("embedding", "generation"),
            )
        assert result["abstention_reason"] == "unverified_grounding" and result["evidence"] == []

    def neutral_adapter(self, engine, client, path, auth, question):
        observed = []

        class NeutralFixture:
            def embedding(self, original):
                assert original == question
                return OfflineEmbedding()

            def complete(self, original, rows):
                assert original == question and rows
                observed.extend(row["id"] for row in rows)
                return frame_json({"outcome": "insufficient", "claims": [], "message": ""})

        with patch.object(engine, "_binding", return_value=NeutralFixture()):
            result = self.query(
                "provider-neutral-fixture", client, path, auth, question, status=200, stages=()
            )
            assert result["abstention_reason"] == "insufficient_evidence"
        assert observed == self.evidence[-1]["trace"]["rendered_ids"]
        assert self.evidence[-1]["trace"]["offered_ids"] == []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("state", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    ledger = args.state / "development-usage.sqlite3"
    if not ledger.is_file() or args.report.exists():
        parser.error("Use the existing integration ledger and a fresh report path")
    with closing(sqlite3.connect(ledger)) as db:
        if db.execute("SELECT COUNT(*) FROM framework_query").fetchone()[0] > 40:
            parser.error("Fewer than 24 authorized query slots remain")
    evidence = []
    try:
        checks = Checks(args.state, args.release, evidence)
        checks.browser_contract()
        checks.bearer_contract()
    finally:
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(evidence, stream, indent=2)
            stream.write("\n")


if __name__ == "__main__":
    main()
