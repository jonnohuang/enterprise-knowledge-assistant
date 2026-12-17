"""Credential-free Gemini-shaped wire recording through EKA reservation guards."""

import json
import os
import sqlite3
from contextlib import closing
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha256
from stat import S_IMODE
from threading import Lock
from time import monotonic, time

from . import development_spend as spend
from .development import DevelopmentUsage
from .egress import CampaignFailure
from .embeddings import EmbeddingProfile, OfflineEmbedding
from .framework_pipeline import frame_json, strict_json
from .hosted import EMBEDDING_PROFILE, EmbeddingRequest
from .knowledge import EMPLOYEE, ROUTINE
from .knowledge_gemini import MAX_OUTPUT, GeminiStructuredTransport, StructuredRequest, _schema
from .knowledge_grounding import ANSWER_INSTRUCTION, ANSWER_SCHEMA
from .portfolio_r2 import SAFETY_SETTINGS

DISCLOSURE = "eka-framework-b-recording-v1"
MAX_QUERIES = 48
MAX_WIRE_CALLS = 96


class FixtureEmbedding(OfflineEmbedding):
    profile = EmbeddingProfile(
        EMBEDDING_PROFILE.name, OfflineEmbedding.profile.dimension, DISCLOSURE
    )


def decode_payload(payload):
    if (
        type(payload) is not dict
        or payload.keys() != {"profile", "question", "parts", "evidence"}
        or payload["profile"] != EMPLOYEE
        or payload["parts"] != [{"part": 1, "search": payload["question"], "procedure": True}]
    ):
        raise ValueError("Invalid structured context")
    result = []
    for passage in payload["evidence"]:
        if (
            passage.keys() != {"source", "title", "section", "text", "parts"}
            or passage["title"] != ""
            or passage["section"] != []
            or passage["parts"] != [1]
        ):
            raise ValueError("Invalid structured evidence")
        result.append({"id": passage["source"], "text": passage["text"]})
    return payload["question"], result


@dataclass(frozen=True)
class Admission:
    principal: str
    session: str | None = None
    epoch: int | None = None


@dataclass
class WireRequest:
    request_id: str
    deadline: float
    admission: Admission
    evidence: object = None
    payload: dict | None = None
    rendered: tuple | None = None
    stage: str | None = None
    digest: str | None = None
    attempt: int | None = None
    provider_request: object = None

    @property
    def binding(self):
        return frame_json(
            {
                "build": asdict(self.evidence.build),
                "profile": EMPLOYEE,
                "disclosure": DISCLOSURE,
                "principal": self.admission.principal,
                "epoch": self.admission.epoch,
                "deadline": self.deadline,
                "model": self.provider_request.model,
            }
        )


_request = ContextVar("framework_recording_request")


class RecordingUsage(DevelopmentUsage):
    def __init__(self, directory, attempt_limit):
        if not 0 <= attempt_limit <= MAX_WIRE_CALLS or type(attempt_limit) is not int:
            raise ValueError("Invalid recording allowance")
        path = directory / "development-usage.sqlite3"
        if path.exists():
            if (
                path.is_symlink()
                or path.stat().st_uid != os.getuid()
                or S_IMODE(path.stat().st_mode) != 0o600
            ):
                raise ValueError("Recording ledger must be an owner-only regular file")
            try:
                with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    scope = db.execute(
                        "SELECT disclosure, attempt_limit FROM framework_recording"
                    ).fetchone()
            except sqlite3.Error as exc:
                raise ValueError("Existing state is not a framework recording ledger") from exc
            if scope != (DISCLOSURE, attempt_limit):
                raise ValueError("Existing recording authority changed")
        self.attempt_limit = attempt_limit
        super().__init__(directory)
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS framework_recording (
                    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
                    disclosure TEXT NOT NULL, attempt_limit INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS framework_window (
                    singleton INTEGER PRIMARY KEY CHECK (singleton=1), expires REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS framework_snapshot (
                    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
                    fixture TEXT NOT NULL, checksum TEXT NOT NULL, content BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS framework_query (
                    sequence INTEGER PRIMARY KEY,
                    request_id TEXT NOT NULL UNIQUE,
                    surface TEXT NOT NULL,
                    status INTEGER,
                    trace TEXT
                );
                CREATE TABLE IF NOT EXISTS framework_attempt (
                    attempt INTEGER PRIMARY KEY REFERENCES development_attempt(id),
                    request_id TEXT NOT NULL REFERENCES framework_query(request_id),
                    stage TEXT NOT NULL, digest TEXT NOT NULL, build TEXT NOT NULL,
                    epoch INTEGER, output_hold INTEGER NOT NULL,
                    admitted INTEGER NOT NULL DEFAULT 0,
                    started INTEGER NOT NULL DEFAULT 0,
                    reported_input INTEGER, reported_output INTEGER,
                    UNIQUE (request_id, stage)
                );
            """)
            db.execute(
                "INSERT OR IGNORE INTO framework_recording VALUES (1, ?, ?)",
                (DISCLOSURE, attempt_limit),
            )
            db.execute(
                """INSERT OR IGNORE INTO framework_window VALUES
                (1, coalesce((SELECT min(started) FROM development_attempt), ?) + ?)""",
                (time(), 4 * 60 * 60),
            )
            if (
                db.execute("SELECT disclosure, attempt_limit FROM framework_recording").fetchone()
                != (DISCLOSURE, attempt_limit)
                or db.execute("SELECT COUNT(*) FROM framework_attempt").fetchone()
                != db.execute("SELECT COUNT(*) FROM development_attempt").fetchone()
            ):
                raise ValueError("Invalid or mixed recording ledger")

    def connect(self):
        db = super().connect()
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def snapshot(self, fixture, build):
        with closing(self.connect()) as db, db:
            saved = db.execute(
                "SELECT fixture, checksum, content FROM framework_snapshot"
            ).fetchone()
            if saved is None:
                content = build()
                db.execute(
                    "INSERT INTO framework_snapshot VALUES (1, ?, ?, ?)",
                    (fixture, sha256(content).hexdigest(), content),
                )
                return content
            binding, checksum, content = saved
            if binding != fixture or sha256(content).hexdigest() != checksum:
                raise ValueError("Synthetic snapshot identity changed")
            return content

    def remaining(self, db):
        total = db.execute("SELECT COUNT(*) FROM framework_attempt").fetchone()[0]
        return max(0, self.attempt_limit - total)

    def _wait_seconds(self, db, model, input_tokens, now):
        if not self.remaining(db):
            raise CampaignFailure("exhausted")
        return 0

    def record_attempt(self, db, attempt, _day):
        request = _request.get()
        if request.stage is None or request.digest is None or request.attempt is not None:
            raise CampaignFailure("forbidden")
        try:
            db.execute(
                """INSERT INTO framework_attempt
                (attempt, request_id, stage, digest, build, epoch, output_hold)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    attempt,
                    request.request_id,
                    request.stage,
                    request.digest,
                    request.binding,
                    request.admission.epoch,
                    0 if request.stage == "embedding" else spend.MAX_MODEL_OUTPUT,
                ),
            )
        except sqlite3.IntegrityError:
            raise CampaignFailure("forbidden") from None
        request.attempt = attempt


class RecordingControl:
    def __init__(self, directory, attempt_limit, surface):
        if surface not in {"browser", "bearer"} or directory.name != "framework-b-recording":
            raise ValueError("Use a dedicated framework-b-recording state directory")
        if directory.is_symlink():
            raise ValueError("Recording state must be a private directory")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.stat().st_uid != os.getuid() or S_IMODE(directory.stat().st_mode) != 0o700:
            raise ValueError("Recording state requires a private directory")
        fd = os.open(directory / "worker.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
        self.worker = os.fdopen(fd, "rb")
        try:
            flock(self.worker, LOCK_EX | LOCK_NB)
            self.usage = RecordingUsage(directory, attempt_limit)
        except BaseException:
            self.worker.close()
            raise
        self.surface = surface
        self.gate = Lock()
        self.session = None
        self.epoch = 0
        self.consent_until = 0
        with closing(self.usage.connect()) as db:
            self.expires_at = db.execute("SELECT expires FROM framework_window").fetchone()[0]

    def close(self):
        self.worker.close()

    def begin(self, request_id):
        with closing(self.usage.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM framework_query").fetchone()[0] >= MAX_QUERIES:
                raise CampaignFailure("exhausted")
            db.execute(
                "INSERT INTO framework_query(request_id, surface) VALUES (?, ?)",
                (request_id, self.surface),
            )

    def finish(self, request_id, *, status=None, trace=None):
        with closing(self.usage.connect()) as db, db:
            if status is not None:
                db.execute(
                    "UPDATE framework_query SET status=? WHERE request_id=?", (status, request_id)
                )
            if trace is not None:
                db.execute(
                    "UPDATE framework_query SET trace=? WHERE request_id=?",
                    (json.dumps(trace, sort_keys=True), request_id),
                )

    def sign_in(self, session):
        with self.gate:
            self.epoch += 1
            self.session = session
            self.consent_until = 0

    def consent(self, session, expires_at, grant):
        with self.gate:
            if session != self.session or not time() < min(expires_at, self.expires_at):
                raise CampaignFailure("forbidden")
            if not grant or self.consent_until <= time():
                self.epoch += 1
                self.consent_until = min(expires_at, self.expires_at) if grant else 0

    def check_session(self, session):
        with self.gate:
            if session is None or session != self.session or time() >= self.expires_at:
                raise CampaignFailure("forbidden")

    def summary(self, session):
        with self.gate, closing(self.usage.connect()) as db:
            return {
                "execution": "simulated",
                "remaining": self.usage.remaining(db),
                "typical_attempts": 2,
                "expires_at": datetime.fromtimestamp(self.expires_at, timezone.utc).isoformat(),
                "consent": session == self.session and self.consent_until > time(),
            }

    def admission(self, principal, session=None):
        with self.gate, closing(self.usage.connect()) as db:
            admission = Admission(principal, session, self.epoch if session is not None else None)
            self.check(admission, float("inf"))
            if self.usage.remaining(db) < 2:
                raise CampaignFailure("exhausted")
            return admission

    def check(self, admission, deadline):
        # Preliminary checks in SQLite reservation transactions must never acquire the gate.
        # Final admission and publication repeat these checks under the gate.
        if monotonic() >= deadline:
            raise CampaignFailure("timeout")
        if (
            self.worker.closed
            or time() >= self.expires_at
            or admission.principal != "aster-operator"
        ):
            raise CampaignFailure("forbidden")
        if self.surface == "browser":
            if (
                admission.session is None
                or admission.session != self.session
                or admission.epoch != self.epoch
                or time() >= self.consent_until
            ):
                raise CampaignFailure("forbidden")
        elif admission.session is not None:
            raise CampaignFailure("forbidden")


class RecordingTransport(GeminiStructuredTransport):
    def __init__(self, control):
        self.control = control
        super().__init__(
            control.usage,
            self._record,
            ROUTINE,
            expected_version=ROUTINE,
            require_free=True,
            embedding_profile=FixtureEmbedding.profile,
            validate_dispatch=self._validate,
            record_attempt=control.usage.record_attempt,
        )

    @classmethod
    def from_env(cls, **kwargs):
        raise ValueError("Framework recording does not accept provider credentials")

    def check_config(self):
        if (
            self.wire != self._record
            or self.validate_dispatch != self._validate
            or self.record_attempt != self.control.usage.record_attempt
            or self.usage is not self.control.usage
            or self.attempts != 1
            or not self.require_free
            or self.allow_document_embeddings
            or self.embedding_profile != FixtureEmbedding.profile
            or self.model != ROUTINE
        ):
            raise CampaignFailure("forbidden")

    def __call__(self, request, *, timeout_seconds):
        self.check_config()
        flight = _request.get()
        flight.stage = "embedding" if isinstance(request, EmbeddingRequest) else "generation"
        flight.attempt = flight.digest = None
        flight.provider_request = request
        return super().__call__(request, timeout_seconds=timeout_seconds)

    def _validate(self, request, url, encoded):
        self.verify_dispatch(request, url, encoded)
        flight = _request.get()
        self.control.check(flight.admission, flight.deadline)
        data = strict_json(encoded)
        if type(request) is EmbeddingRequest:
            if request.texts != (flight.evidence.question,) or data["content"]["parts"] != [
                {"text": flight.evidence.question}
            ]:
                raise CampaignFailure("forbidden")
            flight.evidence.current_rows(flight.evidence.records)
        elif type(request) is StructuredRequest:
            verified = strict_json(data["contents"][0]["parts"][0]["text"])
            if (
                verified != flight.payload
                or request.payload != flight.payload
                or decode_payload(verified) != flight.rendered
                or data["systemInstruction"] != {"parts": [{"text": ANSWER_INSTRUCTION}]}
                or data["generationConfig"]
                != {
                    "candidateCount": 1,
                    "temperature": 0,
                    "maxOutputTokens": MAX_OUTPUT,
                    "thinkingConfig": {"thinkingLevel": "MINIMAL"},
                    "responseMimeType": "application/json",
                    "responseJsonSchema": _schema(ANSWER_SCHEMA),
                }
                or data["safetySettings"] != list(SAFETY_SETTINGS)
            ):
                raise CampaignFailure("forbidden")
            flight.evidence.current_rows(flight.evidence.offered)
        else:
            raise CampaignFailure("forbidden")
        digest = sha256(encoded.encode("utf-8")).hexdigest()
        if flight.digest is not None and flight.digest != digest:
            raise CampaignFailure("forbidden")
        flight.digest = digest

    def _record(self, url, encoded, deadline):
        flight = _request.get()
        digest = sha256(encoded.encode("utf-8")).hexdigest()
        with self.control.gate, closing(self.usage.connect()) as db, db:
            self.control.check(flight.admission, min(flight.deadline, deadline))
            self._validate(flight.provider_request, url, encoded)
            fields = (
                flight.attempt,
                flight.request_id,
                flight.stage,
                digest,
                flight.binding,
                flight.admission.epoch,
            )
            # One atomic permit consumption is also the start of the non-network recording.
            # The encoded bytes are captured here; decoding and producing the result follow outside the gate.
            self.control.check(flight.admission, min(flight.deadline, deadline))
            if (
                db.execute(
                    """UPDATE framework_attempt SET admitted=1, started=1
                WHERE attempt=? AND request_id=? AND stage=? AND digest=? AND build=? AND epoch IS ?
                  AND admitted=0 AND started=0""",
                    fields,
                ).rowcount
                != 1
            ):
                raise CampaignFailure("forbidden")
        flight.evidence.trace[flight.stage + "_wire_sha256"] = digest
        flight.evidence.trace[flight.stage + "_wire_bytes"] = len(encoded.encode("utf-8"))
        status, body = self._respond(url, encoded)
        if status == 200:
            try:
                reported = spend.read_usage(strict_json(body), flight.stage == "embedding")
            except ValueError, TypeError, RecursionError:
                reported = None
            if reported is not None:
                with closing(self.usage.connect()) as db, db:
                    db.execute(
                        """UPDATE framework_attempt SET reported_input=?, reported_output=?
                        WHERE attempt=? AND started=1 AND reported_input IS NULL""",
                        (*reported, flight.attempt),
                    )
        return status, body

    def observe(self, *args):
        # Reported synthetic usage is stored by the recorder, including late responses.
        # The production Gemini observer expects a billed spending row.
        return None

    @staticmethod
    def _respond(url, encoded):
        data = strict_json(encoded)
        if url.endswith(":embedContent"):
            text = data["content"]["parts"][0]["text"]
            (vector,) = FixtureEmbedding().embed((text,))
            return 200, json.dumps(
                {
                    "embedding": {"values": vector},
                    "usageMetadata": {"promptTokenCount": len(text.split())},
                }
            )
        context = strict_json(data["contents"][0]["parts"][0]["text"])
        _, rows = decode_payload(context)
        claims = [{"part": 1, "segment_id": row["id"], "text": row["text"]} for row in rows]
        output = {"outcome": "answered", "claims": claims, "message": ""}
        return 200, json.dumps(
            {
                "modelVersion": ROUTINE,
                "usageMetadata": {
                    "promptTokenCount": 100,
                    "candidatesTokenCount": 40,
                    "totalTokenCount": 140,
                },
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(output)}]}}
                ],
            }
        )
