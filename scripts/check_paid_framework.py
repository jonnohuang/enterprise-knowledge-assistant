"""Offline verification of the actual paid framework boundary in eka-dev."""

import argparse
import json
import secrets
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from threading import Event
from time import monotonic, sleep, time
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.eka import api, gemini_http
from src.eka import development_spend as spend
from src.eka.framework_gemini import (
    LIVE_DISCLOSURE,
    PAID_LINK_SCHEMA,
    FrameworkGeminiScope,
    FrameworkPaidUsage,
    PaidGeminiWire,
    PublicPrompt,
    runtime_sha256,
)
from src.eka.framework_pipeline import frame_json, strict_json
from src.eka.framework_profiles import HOSTED_SHA256, LOCK_SHA256
from src.eka.framework_recording import (
    LIVE_ADMISSION_SCHEMA,
    RecordingScope,
    RecordingUsage,
    _request,
)
from src.eka.framework_recovery import FrameworkRecovery, _require_isolation
from src.eka.knowledge import EMPLOYEE, ROUTINE, WIX
from src.eka.knowledge_grounding import _plain, _source_units, customer_wording
from src.eka.sufficiency import terms

ORIGIN = "http://127.0.0.1"
DNS = "How do I check Wix A and CNAME lookups?"
BOOKING = "Can I let people book appointments on a Wix site?"
LAPTOP = "Where do I request a replacement laptop?"
CONTACT = "How can I contact Wix Customer Care?"


class PendingFixture:
    def __init__(self, scenario, deadline, data):
        self.scenario = scenario
        self.deadline = deadline
        self.data = data
        self.returncode = None
        self.stdout = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def poll(self):
        return self.returncode

    def kill(self):
        self.scenario.kills += 1
        self.returncode = -9

    def communicate(self, input=None, timeout=None):
        assert input is None and timeout is not None and timeout > 0
        assert not self.scenario.engine.control.gate.locked()
        if self.scenario.behavior == "cancel":
            raise subprocess.TimeoutExpired("isolated fixture", timeout)
        if self.scenario.behavior == "late":
            self.scenario.entered.set()
            assert self.scenario.resume.wait(7)
        self.returncode = 0
        return self.data, None


class Scenario:
    def __init__(self, root, name, prompts, *, incremental=1_000_000_000):
        self.root = root / name
        self.root.mkdir(mode=0o700)
        self.local = self.root / "live-admission"
        self.paid = self.root / "simulated-paid"
        self.path = self.root / "scope.json"
        self.behavior = None
        self.entered = Event()
        self.resume = Event()
        self.kills = 0
        self.wire = []
        starts = int(time()) - 1
        self.scope = FrameworkGeminiScope(
            approval=LIVE_DISCLOSURE,
            workspace="eka-development-original",
            terms="gemini-paid-reviewed-public-and-synthetic",
            profiles=[EMPLOYEE, WIX],
            expires_at=starts + 3599,
            max_attempts=8,
            credential_binding="0" * 64,
            reference=f"customer-framework-test-{name}",
            runtime_sha256=runtime_sha256(),
            executable=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            index_checksums=HOSTED_SHA256,
            profile_lock=LOCK_SHA256,
            model=ROUTINE,
            model_version=ROUTINE,
            embedding_revision="customer-demo-r1",
            project="isolated-disposable-fixture",
            local_state=str(self.local),
            paid_state=str(self.paid),
            principal="aster-operator",
            starts_at=starts,
            max_queries=4,
            max_wire_starts=8,
            incremental_nano_usd=incremental,
            cumulative_nano_usd=spend.CAP_NANO_USD,
            embedding_input_rate=300,
            generation_input_rate=500,
            generation_output_rate=3000,
            tariff_record="Nonbillable test fixture",
            billed_output_limit=4096,
            prompts=[PublicPrompt(surface=s, profile=p, question=q) for s, p, q in prompts],
        )
        raw = self.scope.model_dump_json().encode()
        self.path.write_bytes(raw)
        self.path.chmod(0o600)
        self.scope_digest = sha256(raw).hexdigest()
        self.processing = LIVE_DISCLOSURE + ":" + self.scope_digest[:24]
        scope = RecordingScope(self.local.name, self.processing, 4, 8, (EMPLOYEE, WIX))
        self.local_usage = RecordingUsage(self.local, 8, scope)
        with closing(self.local_usage.connect()) as db, db:
            db.executescript(LIVE_ADMISSION_SCHEMA)
            db.execute("UPDATE framework_window SET expires=?", (self.scope.expires_at,))
            db.execute(
                "INSERT INTO framework_live_lease VALUES (1, ?, ?, ?)",
                (self.scope_digest, starts, self.scope.expires_at),
            )
        self.usage = FrameworkPaidUsage(self.paid)
        budget = spend.CampaignBudget(
            self.scope.reference,
            starts,
            self.scope.expires_at,
            self.scope.cumulative_nano_usd,
            300,
            500,
            3000,
            self.scope.tariff_record,
        )
        with closing(self.usage.connect()) as db, db:
            db.executescript(PAID_LINK_SCHEMA)
            db.execute("INSERT INTO development_spending_window VALUES (1, ?)", (spend.WINDOW,))
            db.execute("INSERT INTO development_billed_output_limit VALUES (?,?)", (ROUTINE, 4096))
            db.execute(
                "INSERT INTO development_spend_approval VALUES (?,?)",
                (budget.reference, budget.binding),
            )
            db.execute(
                "INSERT INTO framework_paid_lease VALUES (?,?)",
                (budget.reference, self.scope_digest),
            )
        self.paid_wire = PaidGeminiWire(
            self.scope, self.path, self.scope_digest, self.usage, self.start
        )

    def draft(self, question, nodes, *, foreign=False):
        for node in nodes:
            for quote in _source_units(node["text"]):
                text = " ".join(_plain(quote).split())
                if customer_wording(text, quote, node["text"]) and terms(question) & terms(quote):
                    return {
                        "outcome": "partial",
                        "message": "",
                        "claims": [
                            {
                                "segment_id": "0" * 64 if foreign else node["id"],
                                "text": text,
                                "quote": quote,
                            }
                        ],
                    }
        return {"outcome": "insufficient", "message": "", "claims": []}

    def start(self, url, encoded, deadline, dispatch):
        flight = _request.get()
        digest = sha256(encoded.encode()).hexdigest()
        assert flight.digest == digest
        with closing(self.usage.connect()) as db:
            link = db.execute(
                """SELECT l.launch_state, s.reserved FROM framework_paid_link l
                   JOIN development_spend s USING(attempt_id) WHERE local_attempt=? AND digest=?""",
                (flight.attempt, digest),
            ).fetchone()
        assert link[0] == "reserved" and link[1] > 0
        if self.behavior == "revoke":
            self.entered.set()
            assert self.resume.wait(7)

        def popen(args, **options):
            assert self.engine.control.gate.locked() and monotonic() < deadline
            assert args[:7] == [
                "curl",
                "--disable",
                "--config",
                "-",
                "--proto",
                "=https",
                "--max-time",
            ]
            assert "--max-filesize" in args
            fd = options["stdin"]
            config = fd.read().decode("ascii")
            assert f"url = {gemini_http._curl_value(url)}" in config
            assert f"data-binary = {gemini_http._curl_value(encoded)}" in config
            if self.behavior == "no-start":
                raise OSError("Controlled process creation failure")
            self.wire.append(
                {
                    "stage": flight.stage,
                    "wire_sha256": digest,
                    "bytes": len(encoded.encode()),
                    "deadline_remaining_ms": round((deadline - monotonic()) * 1000),
                }
            )
            if flight.stage == "embedding":
                wire = strict_json(encoded)
                assert wire["taskType"] == "RETRIEVAL_QUERY"
                assert wire["outputDimensionality"] == 768
                raw = {
                    "embedding": {"values": [1.0, *([0.0] * 767)]},
                    "usageMetadata": {"promptTokenCount": 8},
                }
            elif self.behavior == "missing":
                raw = {"modelVersion": ROUTINE, "candidates": []}
            else:
                wire = strict_json(encoded)
                context = strict_json(wire["contents"][0]["parts"][0]["text"])
                assert context["question"] == flight.rendered[0]
                assert [row["source"] for row in context["evidence"]] == [
                    row["id"] for row in flight.rendered[1]
                ]
                assert wire["generationConfig"]["responseMimeType"] == "application/json"
                draft = self.draft(
                    flight.rendered[0], flight.rendered[1], foreign=self.behavior == "forged"
                )
                raw = {
                    "modelVersion": ROUTINE,
                    "usageMetadata": {
                        "promptTokenCount": 100,
                        "candidatesTokenCount": 20,
                        "thoughtsTokenCount": 5,
                        "totalTokenCount": 125,
                    },
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": frame_json(draft)}]},
                        }
                    ],
                }
            return PendingFixture(self, deadline, frame_json(raw).encode() + b"\n200")

        with patch.object(gemini_http.subprocess, "Popen", popen):
            return gemini_http._start_paid_request(
                url, "nonbillable-fixture", encoded, deadline, dispatch
            )

    @contextmanager
    def app(self, release, indexes, *, surface="browser", profile=EMPLOYEE):
        self.engine = FrameworkRecovery(
            self.local,
            release=release,
            gemini_indexes=indexes,
            surface=surface,
            bearer_profile=profile,
            paid_fixture=self.paid_wire,
        )
        token = secrets.token_urlsafe(32)
        try:
            config = api.DemoConfig("test", self.engine.database, self.scope.principal, token)
            yield api.create_app(config, recovery=self.engine), token
        finally:
            self.engine.close()

    def audit(self):
        with closing(self.usage.connect()) as db:
            columns = (
                "request_id",
                "stage",
                "launch_state",
                "reserved",
                "accounted",
                "reported_input",
                "reported_output",
                "outcome",
            )
            paid = [
                dict(zip(columns, row, strict=True))
                for row in db.execute("""
                SELECT l.request_id,l.stage,l.launch_state,s.reserved,s.accounted,s.reported_input,
                       s.reported_output,a.outcome FROM framework_paid_link l
                    JOIN development_spend s USING(attempt_id)
                    JOIN development_attempt a ON a.id=l.attempt_id ORDER BY l.attempt_id
            """)
            ]
        with closing(self.local_usage.connect()) as db:
            local = db.execute("SELECT count(*) FROM framework_query").fetchone()[0]
            states = db.execute(
                "SELECT stage,admitted,started,reported_input FROM framework_attempt ORDER BY attempt"
            ).fetchall()
        return {
            "queries": local,
            "paid": paid,
            "local_stages": states,
            "observed_starts": self.wire,
            "kills": self.kills,
        }


def browser(profile, revision=None):
    headers = {"X-EKA-Demo": "browser", "X-EKA-Profile": profile, "Origin": ORIGIN}
    if revision is not None:
        headers["X-EKA-Processing-Scope"] = revision
    return headers


def get_browser(client, token, scenario, *, profile=WIX):
    headers = browser(profile, scenario.processing)
    assert client.get("/demo/samples").json()["provider_name"] == "Google Gemini"
    assert (
        client.post("/demo/access", headers={**headers, "X-EKA-Access": token}).status_code == 200
    )
    assert client.post("/demo/consent?grant=true", headers=browser(profile)).status_code == 403
    response = client.post("/demo/consent?grant=true", headers=headers)
    assert response.status_code == 200 and response.json()["consent"]
    return headers


def verify(root, release, indexes, checks, scenarios):
    def create(name, prompts, **kwargs):
        scenario = Scenario(root, name, prompts, **kwargs)
        scenarios[name] = scenario
        return scenario

    s = create(
        "browser", [("browser", WIX, DNS), ("browser", WIX, BOOKING), ("browser", WIX, CONTACT)]
    )
    with (
        s.app(release, indexes) as (application, token),
        TestClient(application, base_url=ORIGIN, client=("127.0.0.1", 59001)) as client,
    ):
        headers = get_browser(client, token, s)
        answer = client.post("/demo/query", headers=headers, json={"question": DNS})
        assert answer.status_code == 200
        payload = answer.json()
        assert payload["status"] == "answered" and payload["evidence"]
        path = "/demo/evidence/" + payload["evidence"][0]["evidence_id"]
        assert (
            client.get(path, headers=headers).json()["excerpt"] == payload["evidence"][0]["excerpt"]
        )
        assert client.post("/demo/consent?grant=false", headers=headers).json()["consent"] is False
        assert client.get(path, headers=headers).status_code == 200
        assert client.post("/demo/consent?grant=true", headers=headers).json()["consent"]
        checks.append(
            "paid browser encode/reserve/start/finish, exact citation and separate local read"
        )

        s.behavior = "revoke"
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(
                client.post, "/demo/query", headers=headers, json={"question": BOOKING}
            )
            try:
                assert s.entered.wait(7)
                assert (
                    client.post("/demo/consent?grant=false", headers=headers).json()["consent"]
                    is False
                )
            finally:
                s.resume.set()
            assert future.result(timeout=8).status_code == 403
        assert s.audit()["paid"][-1]["launch_state"] == "reserved"
        checks.append("revocation after both commits prevents process start and retains paid hold")

        assert client.post("/demo/consent?grant=true", headers=headers).json()["consent"]
        s.behavior = "late"
        s.entered.clear()
        s.resume.clear()
        with patch.object(api, "DEADLINE_SECONDS", 3), ThreadPoolExecutor(1) as pool:
            future = pool.submit(
                client.post, "/demo/query", headers=headers, json={"question": CONTACT}
            )
            try:
                assert s.entered.wait(2.5)
                sleep(3.05)
                assert not future.done()
                assert (
                    client.post(
                        "/demo/query", headers=headers, json={"question": CONTACT}
                    ).status_code
                    == 429
                )
            finally:
                s.resume.set()
            assert future.result(timeout=7).status_code == 504
        assert s.audit()["paid"][-1]["reported_input"] == 8
    with (
        s.app(release, indexes) as (application, token),
        TestClient(application, base_url=ORIGIN, client=("127.0.0.1", 59001)) as client,
    ):
        assert (
            client.post("/demo/query", headers=browser(WIX), json={"question": DNS}).status_code
            == 429
        )
    checks.append(
        "late reported usage settled, worker retained until exit, restart did not refill aggregate quota"
    )

    s = create(
        "failures",
        [
            ("bearer", EMPLOYEE, LAPTOP),
            ("bearer", EMPLOYEE, "Where can I get help with my GitLab laptop?"),
        ],
    )
    with (
        s.app(release, indexes, surface="bearer") as (application, token),
        TestClient(application, base_url=ORIGIN, client=("127.0.0.1", 59001)) as client,
    ):
        auth = {"Authorization": "Bearer " + token}
        s.behavior = "no-start"
        assert client.post("/v1/query", headers=auth, json={"question": LAPTOP}).status_code == 503
        assert s.audit()["paid"][-1]["launch_state"] == "no_start"
        s.behavior = "cancel"
        denied = client.post(
            "/v1/query",
            headers=auth,
            json={"question": "Where can I get help with my GitLab laptop?"},
        )
        assert denied.status_code == 504 and s.kills == 1
        assert s.audit()["paid"][-1]["launch_state"] == "started"
        assert s.audit()["paid"][-1]["reported_input"] is None
        assert (
            client.post(
                "/v1/query",
                headers=auth,
                json={"question": "Where can I get help with my GitLab laptop?"},
            ).status_code
            == 429
        )
    checks.append(
        "initialization failure retained no-start hold, timeout reaped worker, unknown usage stopped dispatch"
    )

    s = create("invalid", [("bearer", WIX, DNS)])
    with (
        s.app(release, indexes, surface="bearer", profile=WIX) as (application, token),
        TestClient(application, base_url=ORIGIN, client=("127.0.0.1", 59001)) as client,
    ):
        auth = {"Authorization": "Bearer " + token}
        s.behavior = "forged"
        answer = client.post("/v1/query", headers=auth, json={"question": DNS})
        assert (
            answer.status_code == 200
            and answer.json()["abstention_reason"] == "unverified_grounding"
        )
        assert s.audit()["paid"][-1]["reported_output"] == 25
    checks.append("forged citation suppressed with billed thinking settled")


def verify_missing(root, release, indexes, checks, scenarios):
    s = Scenario(root, "missing-usage", [("bearer", WIX, DNS)])
    scenarios["missing-usage"] = s
    with (
        s.app(release, indexes, surface="bearer", profile=WIX) as (application, token),
        TestClient(application, base_url=ORIGIN, client=("127.0.0.1", 59001)) as client,
    ):
        auth = {"Authorization": "Bearer " + token}
        s.behavior = "missing"
        assert client.post("/v1/query", headers=auth, json={"question": DNS}).status_code == 502
        last = s.audit()["paid"][-1]
        assert last["stage"] == "generation" and last["launch_state"] == "started"
        assert last["reported_output"] is None and last["reserved"] == last["accounted"]
        assert s.paid_wire.remaining() == 0
    checks.append("malformed generation usage retains the paid hold and blocks further dispatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("release", type=Path)
    parser.add_argument("indexes", type=Path)
    parser.add_argument("--missing-only", action="store_true")
    args = parser.parse_args()
    _require_isolation()
    args.root.mkdir(mode=0o700)  # Prevent inadvertent experiment restarts.
    results = []
    scenarios = {}
    try:
        if not args.missing_only:
            verify(args.root, args.release, args.indexes, results, scenarios)
        verify_missing(args.root, args.release, args.indexes, results, scenarios)
    finally:
        audit = {name: scenario.audit() for name, scenario in scenarios.items()}
        (args.root / "evidence.json").write_text(
            json.dumps({"checks": results, "scopes": audit}, indent=2) + "\n"
        )
    print(f"{len(results)} paid framework boundary assertions passed")


if __name__ == "__main__":
    main()
