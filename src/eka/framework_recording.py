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
from pathlib import Path
from stat import S_IMODE
from threading import Lock
from time import monotonic, time

from . import development_spend as spend
from .development import DevelopmentUsage
from .development_quota import REQUEST_BYTES
from .egress import CampaignFailure
from .embeddings import EmbeddingProfile, OfflineEmbedding
from .framework_pipeline import ContextOverflow, frame_json, strict_json
from .framework_profiles import question_policy, shipping_verification
from .hosted import EMBEDDING_PROFILE, EmbeddingRequest, GeminiEmbedding
from .knowledge import EMPLOYEE, ROUTINE, WIX
from .knowledge_gemini import (
    MAX_OUTPUT,
    ExactEmbeddingQuestion,
    GeminiStructuredGenerator,
    GeminiStructuredTransport,
    StructuredRequest,
    _query_call,
    _schema,
)
from .knowledge_grounding import (
    ANSWER_INSTRUCTION,
    ANSWER_SCHEMA,
    CUSTOMER_ANSWER_INSTRUCTION,
    CUSTOMER_ANSWER_SCHEMA,
    _plain,
    _source_units,
    customer_wording,
)
from .portfolio_r2 import SAFETY_SETTINGS
from .sufficiency import terms

DISCLOSURE = "eka-framework-b-recording-v1"
MAX_QUERIES = 48
MAX_WIRE_CALLS = 96


@dataclass(frozen=True)
class RecordingScope:
    directory: str
    disclosure: str
    query_limit: int
    attempt_limit: int
    profiles: tuple[str, ...]


BADGE_SCOPE = RecordingScope(
    "framework-b-recording", DISCLOSURE, MAX_QUERIES, MAX_WIRE_CALLS, (EMPLOYEE,)
)
CUSTOMER_SCOPE = RecordingScope(
    "framework-pre-c-recording", "eka-framework-pre-c-offline-v1", 64, 128, (EMPLOYEE, WIX)
)

# Owner-authorized continuation 7816566185 shares its fixed ledger across both
# surfaces and all provider rehearsals. Nothing at normal startup mints a lease.
CONTINUATION_ROOT = Path("/tmp/eka-framework-continuation-7816566185")
CONTINUATION_SCOPE = RecordingScope(
    "framework-pre-c-continuation",
    "eka-framework-pre-c-offline-7816566185",
    64 - 28,
    128 - 26,
    (EMPLOYEE, WIX),
)
CONTINUATION_EXPIRY = datetime.fromisoformat("2026-12-17T22:34:00+00:00").timestamp()
PRIOR_LEDGER_SHA256 = "b4ecf1dc15908a0fd3c35078a7b9e5bf606d12d9d284418bc6559446d986730f"
CONTINUATION_BINDING = ("7816566185", PRIOR_LEDGER_SHA256, 28, 26, 26)


def continuation_lease(directory):
    if directory != CONTINUATION_ROOT / CONTINUATION_SCOPE.directory:
        raise ValueError("Use the authorized continuation state directory")
    prior = CONTINUATION_ROOT / "prior-integration.sqlite3"
    if (
        prior.is_symlink()
        or prior.stat().st_uid != os.getuid()
        or S_IMODE(prior.stat().st_mode) != 0o400
        or sha256(prior.read_bytes()).hexdigest() != PRIOR_LEDGER_SHA256
    ):
        raise ValueError("The original integration ledger does not match its freeze")
    ledger = directory / "development-usage.sqlite3"
    if not ledger.is_file() or ledger.is_symlink():
        raise ValueError("The one-time continuation ledger is required")
    try:
        with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as db:
            window = db.execute("SELECT expires FROM framework_window").fetchone()
            binding = db.execute(
                "SELECT reference, prior_sha256, queries, reservations, starts FROM framework_lease"
            ).fetchall()
    except sqlite3.Error as exc:
        raise ValueError("The one-time continuation ledger is unavailable") from exc
    if window != (CONTINUATION_EXPIRY,) or binding != [CONTINUATION_BINDING]:
        raise ValueError("The continuation ledger has a different lease")


class FixtureEmbedding(OfflineEmbedding):
    profile = EmbeddingProfile(
        EMBEDDING_PROFILE.name, OfflineEmbedding.profile.dimension, DISCLOSURE
    )


def decode_payload(payload, profile=EMPLOYEE, *, customer=False):
    keys = {"profile", "question", "evidence"}
    if not customer:
        keys.add("parts")
    if (
        type(payload) is not dict
        or payload.keys() != keys
        or payload["profile"] != profile
        or (
            not customer
            and payload["parts"] != [{"part": 1, "search": payload["question"], "procedure": True}]
        )
    ):
        raise ValueError("Invalid structured context")
    result = []
    for passage in payload["evidence"]:
        fields = {"source", "title", "section", "text"}
        if not customer:
            fields.add("parts")
        if (
            passage.keys() != fields
            or passage["title"] != ""
            or passage["section"] != []
            or (not customer and passage["parts"] != [1])
        ):
            raise ValueError("Invalid structured evidence")
        result.append({"id": passage["source"], "text": passage["text"]})
    return payload["question"], result


@dataclass(frozen=True)
class Admission:
    principal: str
    session: str | None = None
    epoch: int | None = None
    profile: str = EMPLOYEE
    disclosure: str = DISCLOSURE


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
                "profile": self.admission.profile,
                "disclosure": self.admission.disclosure,
                "principal": self.admission.principal,
                "epoch": self.admission.epoch,
                "deadline": self.deadline,
                "model": self.provider_request.model,
            }
        )


_request = ContextVar("framework_recording_request")


class RecordingUsage(DevelopmentUsage):
    def __init__(self, directory, attempt_limit, scope=BADGE_SCOPE):
        if type(attempt_limit) is not int or not 0 <= attempt_limit <= scope.attempt_limit:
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
                    persisted = db.execute(
                        "SELECT disclosure, attempt_limit FROM framework_recording"
                    ).fetchone()
            except sqlite3.Error as exc:
                raise ValueError("Existing state is not a framework recording ledger") from exc
            if persisted != (scope.disclosure, attempt_limit):
                raise ValueError("Existing recording authority changed")
        self.attempt_limit = attempt_limit
        super().__init__(directory, require_existing=scope == CONTINUATION_SCOPE)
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
                (scope.disclosure, attempt_limit),
            )
            db.execute(
                """INSERT OR IGNORE INTO framework_window VALUES
                (1, coalesce((SELECT min(started) FROM development_attempt), ?) + ?)""",
                (time(), 4 * 60 * 60),
            )
            if (
                db.execute("SELECT disclosure, attempt_limit FROM framework_recording").fetchone()
                != (scope.disclosure, attempt_limit)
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
    def __init__(
        self,
        directory,
        attempt_limit,
        surface,
        *,
        scope=BADGE_SCOPE,
        principal="aster-operator",
        processing=None,
    ):
        if surface not in {"browser", "bearer"} or directory.name != scope.directory:
            raise ValueError(f"Use a dedicated {scope.directory} state directory")
        if principal not in (
            {"aster-operator"} if scope == BADGE_SCOPE else {"aster-operator", "aster-escalation"}
        ):
            raise ValueError("Invalid server-selected recording principal")
        if directory.is_symlink():
            raise ValueError("Recording state must be a private directory")
        if scope == CONTINUATION_SCOPE:
            continuation_lease(directory)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.stat().st_uid != os.getuid() or S_IMODE(directory.stat().st_mode) != 0o700:
            raise ValueError("Recording state requires a private directory")
        fd = os.open(directory / "worker.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
        self.worker = os.fdopen(fd, "rb")
        try:
            flock(self.worker, LOCK_EX | LOCK_NB)
            self.usage = RecordingUsage(directory, attempt_limit, scope)
        except BaseException:
            self.worker.close()
            raise
        self.surface = surface
        self.scope = scope
        self.processing = processing or scope.disclosure
        self.principal = principal
        self.profile = EMPLOYEE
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
            if self.scope == CONTINUATION_SCOPE and time() >= self.expires_at:
                raise CampaignFailure("forbidden")
            if (
                db.execute("SELECT COUNT(*) FROM framework_query").fetchone()[0]
                >= self.scope.query_limit
            ):
                raise CampaignFailure("exhausted")
            db.execute(
                "INSERT INTO framework_query(request_id, surface) VALUES (?, ?)",
                (request_id, self.surface),
            )

    def finish(self, request_id, *, status=None, trace=None):
        with closing(self.usage.connect()) as db, db:
            if status is not None:
                db.execute(
                    "UPDATE framework_query SET status=? WHERE request_id=? AND status IS NULL",
                    (status, request_id),
                )
            if trace is not None:
                db.execute(
                    "UPDATE framework_query SET trace=? WHERE request_id=? AND trace IS NULL",
                    (json.dumps(trace, sort_keys=True), request_id),
                )

    def sign_in(self, session):
        with self.gate:
            self.epoch += 1
            self.session = session
            self.consent_until = 0
            self.profile = EMPLOYEE

    def _select(self, session, profile):
        if session is None or session != self.session or profile not in self.scope.profiles:
            raise CampaignFailure("forbidden")
        if profile != self.profile:
            self.epoch += 1
            self.profile = profile
            self.consent_until = 0

    def consent(self, session, expires_at, grant, profile=EMPLOYEE):
        with self.gate:
            if session != self.session or not time() < min(expires_at, self.expires_at):
                raise CampaignFailure("forbidden")
            self._select(session, profile)
            if not grant or self.consent_until <= time():
                self.epoch += 1
                self.consent_until = min(expires_at, self.expires_at) if grant else 0

    def check_session(self, session, profile=None):
        with self.gate:
            self._check_session(session, profile)

    def _check_session(self, session, profile):
        if (
            session is None
            or session != self.session
            or time() >= self.expires_at
            or (profile is not None and profile != self.profile)
        ):
            raise CampaignFailure("forbidden")

    def authorize_evidence(self, principal, profile, session, *, epoch=None):
        with self.gate:
            if (
                self.worker.closed
                or time() >= self.expires_at
                or principal != self.principal
                or profile not in self.scope.profiles
                or (epoch is not None and epoch != self.epoch)
            ):
                raise CampaignFailure("forbidden")
            if self.surface == "browser":
                self._check_session(session, profile)
            elif session is not None:
                raise CampaignFailure("forbidden")
            return self.epoch

    def summary(self, session, profile=EMPLOYEE):
        with self.gate, closing(self.usage.connect()) as db:
            self._select(session, profile)
            return {
                "execution": "simulated",
                "remaining": self.usage.remaining(db),
                "typical_attempts": 2,
                "expires_at": datetime.fromtimestamp(self.expires_at, timezone.utc).isoformat(),
                "consent": session == self.session and self.consent_until > time(),
                "profile": profile,
            }

    def admission(self, principal, session=None, profile=EMPLOYEE):
        with self.gate, closing(self.usage.connect()) as db:
            if self.surface == "browser":
                self._select(session, profile)
            admission = Admission(
                principal,
                session,
                self.epoch if session is not None else None,
                profile,
                self.processing,
            )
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
            or admission.principal != self.principal
            or admission.profile not in self.scope.profiles
            or admission.disclosure != self.processing
        ):
            raise CampaignFailure("forbidden")
        if self.surface == "browser":
            if (
                admission.session is None
                or admission.session != self.session
                or admission.epoch != self.epoch
                or admission.profile != self.profile
                or time() >= self.consent_until
            ):
                raise CampaignFailure("forbidden")
        elif admission.session is not None:
            raise CampaignFailure("forbidden")


class RecordingTransport(GeminiStructuredTransport):
    def __init__(self, control, *, response_wire=None, index_embedding=None, paid_wire=None):
        self.control = control
        self.response_wire = response_wire
        self.paid_wire = paid_wire
        self.index_embedding = index_embedding or self.offline_embedding
        super().__init__(
            control.usage,
            self._record,
            ROUTINE,
            expected_version=ROUTINE,
            require_free=True,
            embedding_profile=self.index_embedding.profile,
            validate_dispatch=self._validate,
            record_attempt=control.usage.record_attempt,
        )

    @classmethod
    def from_env(cls, **kwargs):
        raise ValueError("Framework recording does not accept provider credentials")

    @property
    def customer(self):
        return self.control.scope != BADGE_SCOPE

    @property
    def offline_embedding(self):
        return OfflineEmbedding() if self.customer else FixtureEmbedding()

    @property
    def protocol(self):
        if self.customer:
            return CUSTOMER_ANSWER_INSTRUCTION, CUSTOMER_ANSWER_SCHEMA
        return ANSWER_INSTRUCTION, ANSWER_SCHEMA

    def encode(self, request):
        method, data = super().encode(request)
        if (
            self.customer
            and isinstance(request, StructuredRequest)
            and len(json.dumps(data, separators=(",", ":")).encode("utf-8")) > REQUEST_BYTES
        ):
            raise ContextOverflow("The actual structured wire exceeds the request limit")
        return method, data

    def check_config(self):
        if (
            self.wire != self._record
            or self.validate_dispatch != self._validate
            or self.record_attempt != self.control.usage.record_attempt
            or self.usage is not self.control.usage
            or self.attempts != 1
            or not self.require_free
            or self.allow_document_embeddings
            or self.embedding_profile != self.index_embedding.profile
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
            flight.evidence.authorize_embedding()
        elif type(request) is StructuredRequest:
            verified = strict_json(data["contents"][0]["parts"][0]["text"])
            instruction, schema = self.protocol
            if (
                verified != flight.payload
                or request.payload != flight.payload
                or decode_payload(verified, flight.admission.profile, customer=self.customer)
                != flight.rendered
                or data["systemInstruction"] != {"parts": [{"text": instruction}]}
                or data["generationConfig"]
                != {
                    "candidateCount": 1,
                    "temperature": 0,
                    "maxOutputTokens": MAX_OUTPUT,
                    "thinkingConfig": {"thinkingLevel": "MINIMAL"},
                    "responseMimeType": "application/json",
                    "responseJsonSchema": _schema(schema),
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
        paid_attempt = (
            None if self.paid_wire is None else self.paid_wire.reserve(encoded, deadline, flight)
        )
        with self.control.gate, closing(self.usage.connect()) as db, db:
            self.control.check(flight.admission, min(flight.deadline, deadline))
            self._validate(flight.provider_request, url, encoded)
            if self.paid_wire is not None:
                self.paid_wire.check(flight)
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
                    """UPDATE framework_attempt SET admitted=1, started=?
                WHERE attempt=? AND request_id=? AND stage=? AND digest=? AND build=? AND epoch IS ?
                  AND admitted=0 AND started=0""",
                    (int(paid_attempt is None), *fields),
                ).rowcount
                != 1
            ):
                raise CampaignFailure("forbidden")
        if paid_attempt is None:
            self._trace_wire_start(flight, digest, encoded)
            status, body = self._response(url, encoded, deadline, flight)
        else:

            def admit_wire_start(wire_deadline):
                with self.control.gate, closing(self.usage.connect()) as db, db:
                    self.control.check(flight.admission, wire_deadline)
                    self.paid_wire.check(flight)
                    if (
                        db.execute(
                            """UPDATE framework_attempt SET started=1
                           WHERE attempt=? AND request_id=? AND stage=? AND digest=?
                             AND build=? AND epoch IS ? AND admitted=1 AND started=0""",
                            fields,
                        ).rowcount
                        != 1
                    ):
                        raise CampaignFailure("forbidden")
                self._trace_wire_start(flight, digest, encoded)

            status, body = self.paid_wire.send(
                paid_attempt, url, encoded, deadline, flight, admit_wire_start
            )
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

    def _trace_wire_start(self, flight, digest, encoded):
        flight.evidence.trace[flight.stage + "_wire_sha256"] = digest
        flight.evidence.trace[flight.stage + "_wire_bytes"] = len(encoded.encode("utf-8"))
        if self.customer and flight.stage == "generation":
            offered = [row["id"] for row in flight.rendered[1]]
            flight.evidence.trace.update(offered_ids=offered, offered=len(offered))

    def _response(self, url, encoded, deadline, flight):
        if self.response_wire is not None:
            return self.response_wire(url, encoded, deadline, flight)
        if self.customer:
            return self._respond_customer(url, encoded)
        return self._respond(url, encoded)

    def observe(self, *args):
        # Reported synthetic usage is stored by the recorder, including late responses.
        # The production Gemini observer expects a billed spending row.
        return None

    def _respond_customer(self, url, encoded):
        data = strict_json(encoded)
        if url.endswith(":embedContent"):
            text = data["content"]["parts"][0]["text"]
            (vector,) = self.offline_embedding.embed((text,))
            return 200, frame_json(
                {
                    "embedding": {"values": vector},
                    "usageMetadata": {"promptTokenCount": len(text.split())},
                }
            )
        context = strict_json(data["contents"][0]["parts"][0]["text"])
        profile = _request.get().admission.profile
        question, rows = decode_payload(context, profile, customer=True)
        guidance = question_policy(profile, question, guidance=True).guidance
        # A deterministic recording fixture for the schema and citation boundary, not a model.
        keywords = terms(question)
        proposals = []
        seen = set()
        for row in rows:
            source = row["text"]
            for unit in (*_source_units(source), *source.split("\n\n")):
                statement = " ".join(_plain(unit).split())
                relevant = shipping_verification(unit) if guidance else keywords & terms(unit)
                if relevant and unit not in seen and customer_wording(statement, unit, source):
                    proposals.append({"segment_id": row["id"], "text": statement, "quote": unit})
                    seen.add(unit)
                    break
            if len(proposals) == 5:
                break
        draft = {
            "outcome": "partial" if proposals else "insufficient",
            "claims": proposals,
            "message": "",
        }
        return 200, frame_json(
            {
                "modelVersion": ROUTINE,
                "usageMetadata": {
                    "promptTokenCount": 100,
                    "candidatesTokenCount": 40,
                    "totalTokenCount": 140,
                },
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": frame_json(draft)}]}}
                ],
            }
        )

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


class GeminiFrameworkBinding:
    """The framework embedding and completion seam for the checked Gemini wire."""

    def __init__(self, transport, flight, guard):
        self.transport = transport
        self.flight = flight
        self.guard = guard

    def embedding(self, question):
        def call(request, *, timeout_seconds):
            return _query_call(
                self.transport, request, self.guard, None, self.flight.deadline, timeout_seconds
            )

        return GeminiEmbedding(
            call, ExactEmbeddingQuestion(question), self.transport.embedding_profile
        )

    def complete(self, question, rows):
        customer = self.transport.customer
        profile = self.flight.admission.profile
        evidence = [
            {"source": row["id"], "text": row["text"], "title": "", "section": []} for row in rows
        ]
        payload = {"profile": profile, "question": question, "evidence": evidence}
        if not customer:
            payload["parts"] = [{"part": 1, "search": question, "procedure": True}]
            for row in evidence:
                row["parts"] = [1]
        if decode_payload(payload, profile, customer=customer) != (question, rows):
            raise CampaignFailure("forbidden")
        self.flight.rendered = (question, rows)
        self.flight.payload = payload
        instruction, schema = self.transport.protocol
        generator = GeminiStructuredGenerator(self.transport, self.guard, None)
        return frame_json(
            generator.generate(
                instruction, payload, schema, max_tokens=MAX_OUTPUT, deadline=self.flight.deadline
            )
        )


# The original offline smoke tools use this name.
RecordingBinding = GeminiFrameworkBinding
