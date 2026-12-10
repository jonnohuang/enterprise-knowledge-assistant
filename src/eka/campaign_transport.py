"""Restart-safe reservations and reusable, bounded Gemini requests."""

import json
import os
import sqlite3
from contextlib import closing, contextmanager
from fcntl import LOCK_EX, LOCK_NB, flock
from pathlib import Path
from stat import S_IMODE, S_ISDIR, S_ISREG
from subprocess import TimeoutExpired
from time import monotonic, sleep, time
from uuid import uuid4

from .campaign import (
    COUNT_TIMEOUT_SECONDS,
    EMBED_INPUT,
    GEN_INPUT,
    MIN_ATTEMPT_INTERVAL_SECONDS,
    RATES,
)
from .egress import CampaignFailure, dispatch_guard
from .embeddings import normalize
from .gemini_http import (
    _ENDPOINT,
    _MAX_REQUEST_BYTES,
    SANDBOX_PLACEHOLDER_PREFIX,
    GeminiHTTP,
    SmokeLimits,
    _generation_response,
    _request,
    _request_payload,
    check_curl,
)
from .hosted import (
    EMBEDDING_PROFILE,
    GENERATION_MODEL,
    MAX_OUTPUT_TOKENS,
    EmbeddingRequest,
    HostedFailure,
    TransportResponse,
    provider_deadline,
)
from .query import InvalidGeneration
from .retrieval import IndexUnavailable
from .telemetry import event

_SCHEMA = """
CREATE TABLE IF NOT EXISTS campaign (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    manifest TEXT NOT NULL,
    ledger_id TEXT NOT NULL,
    halted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS slots (name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    stage TEXT NOT NULL,
    started REAL NOT NULL,
    reserved_tokens INTEGER NOT NULL,
    reserved_cost INTEGER NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    elapsed_ms INTEGER,
    outcome TEXT NOT NULL DEFAULT 'unknown'
);
CREATE TABLE IF NOT EXISTS generation_diagnostics (
    attempt_id INTEGER PRIMARY KEY REFERENCES attempts(id),
    http_status INTEGER,
    validation_stage TEXT,
    finish TEXT
);
"""


class UsageLedger:
    def __init__(self, path: Path, campaign, *, create=True, expected_id=None):
        self.path = path.resolve() if expected_id is None else path
        self.manifest_hash = campaign.manifest_hash
        self.budget = campaign.plan()
        self._file_identity = self._check_private_file() if expected_id is not None else None
        # A crash can consume a reservation, but cannot undo it. Keep the ledger off ephemeral storage.
        with closing(self.connect(create=create)) as db, db:
            if create:
                db.executescript(_SCHEMA)
                db.execute(
                    "INSERT OR IGNORE INTO campaign(id, manifest, ledger_id) VALUES (1, ?, ?)",
                    (self.manifest_hash, uuid4().hex),
                )
            row = db.execute("SELECT ledger_id FROM campaign WHERE id = 1").fetchone()
            if row is None or (expected_id is not None and row[0] != expected_id):
                raise ValueError("Campaign ledger identity mismatch")
            self.ledger_id = row[0]
            self._check_original(db)

    @classmethod
    def open_approved(cls, path: Path, campaign, expected_id: str):
        if not expected_id:
            raise ValueError("Approved campaign ledger identity is required")
        return cls(path, campaign, create=False, expected_id=expected_id)

    def _check_private_file(self):
        try:
            if not self.path.is_absolute() or self.path.resolve() != self.path:
                raise ValueError("Campaign ledger path must be absolute and canonical")
            directory = self.path.parent.lstat()
            ledger = self.path.lstat()
        except OSError:
            raise ValueError("Approved campaign ledger is unavailable") from None
        uid = os.geteuid()
        if (
            not S_ISDIR(directory.st_mode)
            or directory.st_uid != uid
            or S_IMODE(directory.st_mode) != 0o700
            or not S_ISREG(ledger.st_mode)
            or ledger.st_uid != uid
            or S_IMODE(ledger.st_mode) != 0o600
            or ledger.st_nlink != 1
        ):
            raise ValueError(
                "Campaign ledger and directory must be private and owned by the runtime user"
            )
        return ledger.st_dev, ledger.st_ino

    def connect(self, *, create=False):
        if self._file_identity is not None and self._check_private_file() != self._file_identity:
            raise ValueError("Campaign ledger was replaced")
        if create:
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
            os.close(fd)
        return sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=0.2)

    @contextmanager
    def operation(self):
        lock_path = self.path.with_name(self.path.name + ".operation")
        fd = os.open(lock_path, os.O_CREAT | os.O_RDONLY, 0o600)
        with os.fdopen(fd, "rb") as handle:
            try:
                flock(handle, LOCK_EX | LOCK_NB)
            except BlockingIOError:
                raise CampaignFailure("limit") from None
            yield

    def _check_original(self, db, *, halted=0):
        if db.execute(
            "SELECT manifest, ledger_id, halted FROM campaign WHERE id = 1"
        ).fetchone() != (
            self.manifest_hash,
            self.ledger_id,
            halted,
        ):
            raise CampaignFailure("limit")

    def require_active(self, db):
        self._check_original(db)

    def claim(self, slot):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.require_active(db)
            if not db.execute("INSERT OR IGNORE INTO slots VALUES (?)", (slot,)).rowcount:
                raise CampaignFailure("limit")

    def require_eligible_round(self, split, round_id):
        with closing(self.connect()) as db:
            self._eligible_round(db, split, round_id)

    def start_round(self, split, round_id):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            entry = self._eligible_round(db, split, round_id)
            db.execute("INSERT INTO slots VALUES (?)", (entry,))

    def _eligible_round(self, db, split, round_id):
        self.require_active(db)
        slots = {row[0] for row in db.execute("SELECT name FROM slots")}
        entry = f"start:{split}:{round_id}"
        if (
            entry in slots
            or (split == "holdout" and round_id != "baseline")
            or (
                entry != "start:development:baseline"
                and "complete:development:baseline" not in slots
            )
            or (split == "development" and "start:holdout:baseline" in slots)
            or (
                split == "holdout"
                and "start:development:corrective" in slots
                and "complete:development:corrective" not in slots
            )
        ):
            raise CampaignFailure("limit")
        return entry

    @contextmanager
    def exclusive(self):
        # Flock releases on process death. All workers must use this same local ledger.
        with self.path.open("rb") as handle:
            try:
                flock(handle, LOCK_EX | LOCK_NB)
            except BlockingIOError:
                raise CampaignFailure("limit") from None
            yield

    def pace(self, deadline, interval):
        with closing(self.connect()) as db:
            self.require_active(db)
            last = db.execute("SELECT started FROM attempts ORDER BY id DESC LIMIT 1").fetchone()
        delay = max(0, last[0] + interval - time()) if last is not None else 0
        if monotonic() + delay >= deadline:
            raise CampaignFailure("timeout")
        if delay:
            sleep(delay)

    def reserve(self, stage, tokens, cost):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.require_active(db)
            self._check_reservation(db, stage, tokens, cost)
            return db.execute(
                "INSERT INTO attempts(stage, started, reserved_tokens, reserved_cost) VALUES (?, ?, ?, ?)",
                (stage, time(), tokens, cost),
            ).lastrowid

    def _check_reservation(self, db, stage, tokens, cost):
        count, used_tokens, used_cost = db.execute(
            "SELECT count(*), coalesce(sum(reserved_tokens), 0), coalesce(sum(reserved_cost), 0) "
            "FROM attempts"
        ).fetchone()
        used_stage = db.execute(
            "SELECT count(*) FROM attempts WHERE stage = ?", (stage,)
        ).fetchone()[0]
        if (
            count >= self.budget["attempts"]
            or used_stage >= self.budget[stage]
            or used_tokens + tokens > self.budget["reserved_tokens"]
            or used_cost + cost > self.budget["reserved_nano_usd"]
        ):
            raise CampaignFailure("exhausted")

    def finish(self, attempt, elapsed_ms, outcome, input_tokens, output_tokens, diagnostic=None):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._check_finish(db, attempt)
            db.execute(
                "UPDATE attempts SET elapsed_ms=?, outcome=?, input_tokens=?, output_tokens=? WHERE id=?",
                (elapsed_ms, outcome, input_tokens, output_tokens, attempt),
            )
            if diagnostic is not None:
                db.execute(
                    "INSERT INTO generation_diagnostics VALUES (?, ?, ?, ?)",
                    (
                        attempt,
                        diagnostic.get("status"),
                        diagnostic.get("check"),
                        diagnostic.get("finish"),
                    ),
                )

    def _check_finish(self, db, attempt):
        pass

    def stop(self, reason=None):
        with closing(self.connect()) as db, db:
            db.execute("UPDATE campaign SET halted=1")

    def report(self, *, after=0):
        with closing(self.connect()) as db:
            db.row_factory = sqlite3.Row
            rows = [
                dict(row)
                for row in db.execute(
                    "SELECT id, stage, reserved_tokens, reserved_cost, input_tokens, output_tokens, "
                    "elapsed_ms, outcome FROM attempts WHERE id > ? ORDER BY id",
                    (after,),
                )
            ]
            # Historical ledgers predate generation diagnostics.
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='generation_diagnostics' AND type='table'"
            ).fetchone():
                return rows
            diagnostics = {
                row["attempt_id"]: {
                    "http_status": row["http_status"],
                    "validation_stage": row["validation_stage"],
                    "finish": row["finish"],
                }
                for row in db.execute(
                    "SELECT * FROM generation_diagnostics WHERE attempt_id > ?", (after,)
                )
            }
            for row in rows:
                if row["id"] in diagnostics:
                    row["diagnostic"] = diagnostics[row["id"]]
            return rows


class CampaignTransport:
    def __init__(self, ledger, wire, *, interval=MIN_ATTEMPT_INTERVAL_SECONDS):
        self.ledger = ledger
        self._wire = wire
        self._interval = interval

    @classmethod
    def live(cls, ledger, placeholder):
        if not placeholder.startswith(SANDBOX_PLACEHOLDER_PREFIX):
            raise ValueError("Docker sandbox Gemini placeholder is required")
        # Share the accepted credential and proxy validation with the smoke.
        limits = SmokeLimits(1024, 4096, *RATES, 2_100_000)
        GeminiHTTP(placeholder, GENERATION_MODEL, limits)
        check_curl()
        return cls(ledger, lambda url, data, deadline: _request(url, placeholder, data, deadline))

    def _call(
        self, model, method, payload, stage, deadline, decode, *, tokens=0, cost=0, diagnostic=None
    ):
        encoded = json.dumps(payload, separators=(",", ":"))
        if len(encoded) > _MAX_REQUEST_BYTES:
            self.ledger.stop("security")
            raise CampaignFailure("security")
        guard = dispatch_guard.get()
        if guard is None:
            raise CampaignFailure("security")
        try:
            guard()
        except IndexUnavailable:
            raise CampaignFailure("index") from None
        attempt = self.ledger.reserve(stage, tokens, cost)
        started = monotonic()
        outcome = "unavailable"
        input_tokens = output_tokens = None
        try:
            status, raw = self._wire(f"{_ENDPOINT}/models/{model}:{method}", encoded, deadline)
            if type(status) is not int or not 100 <= status <= 599:
                raise CampaignFailure("unavailable")
            if diagnostic is not None:
                diagnostic["status"] = status
                diagnostic["check"] = "http_status"
            if monotonic() >= deadline:
                raise CampaignFailure("timeout")
            if status == 429:
                raise CampaignFailure("quota")
            if status != 200:
                raise CampaignFailure("unavailable")
            if diagnostic is not None:
                diagnostic["check"] = "response_json"
            result, input_tokens, output_tokens = decode(json.loads(raw))
            if monotonic() >= deadline:
                raise CampaignFailure("timeout")
            outcome = "ok"
            return result
        except (CampaignFailure, HostedFailure) as exc:
            outcome = exc.reason
            raise CampaignFailure(outcome) from None
        except TimeoutError, TimeoutExpired:
            outcome = "timeout"
            raise CampaignFailure(outcome) from None
        except ValueError, InvalidGeneration, TypeError, KeyError, RecursionError:
            outcome = "protocol" if stage == "generations" else "security"
            raise CampaignFailure(outcome) from None
        except OSError:
            raise CampaignFailure(outcome) from None
        finally:
            elapsed = round((monotonic() - started) * 1000)
            self.ledger.finish(attempt, elapsed, outcome, input_tokens, output_tokens, diagnostic)
            event(
                "provider_attempt",
                stage=stage,
                outcome=outcome,
                elapsed_ms=elapsed,
                reserved_tokens=tokens,
                reserved_nano_usd=cost,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )

    def __call__(self, request, *, timeout_seconds):
        deadline = provider_deadline.get()
        if deadline is None:
            raise CampaignFailure("forbidden")
        with self.ledger.exclusive():
            try:
                return self._dispatch(request, timeout_seconds, deadline)
            except CampaignFailure as exc:
                if exc.reason not in {"limit", "protocol"}:
                    self.ledger.stop(exc.reason)
                raise

    def _dispatch(self, request, timeout, deadline):
        try:
            method, payload = _request_payload(request)
        except HostedFailure:
            raise CampaignFailure("security") from None
        embedding = isinstance(request, EmbeddingRequest)
        if embedding:
            count_payload = {"contents": [payload["content"]]}
            input_limit, output_limit = EMBED_INPUT, 0
            cost = input_limit * RATES[0]
            stage = {
                "RETRIEVAL_DOCUMENT": "document_embeddings",
                "RETRIEVAL_QUERY": "query_embeddings",
            }[request.task_type]
        else:
            count_payload = {
                "generateContentRequest": {"model": f"models/{request.model}", **payload}
            }
            input_limit, output_limit = GEN_INPUT, MAX_OUTPUT_TOKENS
            cost = input_limit * RATES[1] + output_limit * RATES[2]
            stage = "generations"

        def count(body):
            value = body["totalTokens"]
            if type(value) is not int or not 1 <= value <= input_limit:
                raise CampaignFailure("security")
            return value, value, None

        diagnostics = {}

        def decode(body):
            if embedding:
                vector = body["embedding"]["values"]
                normalize(vector, EMBEDDING_PROFILE.dimension)
                return [vector], None, None
            diagnostics["check"] = "model_version"
            if type(body) is not dict or body.get("modelVersion") != GENERATION_MODEL:
                raise CampaignFailure("security")
            try:
                reply, reported_input, reported_output = _generation_response(
                    body, GENERATION_MODEL, input_limit, diagnostics, campaign=True
                )
            except ValueError, KeyError, TypeError:
                if diagnostics.get("check") == "usage":
                    raise CampaignFailure("security") from None
                raise
            if reported_input != counted:
                diagnostics["check"] = "count_match"
                raise CampaignFailure("security")
            allowed = {item.evidence_id: item.excerpt for item in request.data.evidence}
            if any(set(claim["evidence_ids"]) - allowed.keys() for claim in reply["claims"]):
                diagnostics["check"] = "citation_scope"
                raise CampaignFailure("security")
            if any(
                allowed[key] != claim["text"]
                for claim in reply["claims"]
                for key in claim["evidence_ids"]
            ):
                diagnostics["check"] = "excerpt_mismatch"
            return reply, reported_input, reported_output

        self.ledger.pace(deadline, self._interval)
        counted = self._call(
            request.model,
            "countTokens",
            count_payload,
            "token_counts",
            min(deadline, monotonic() + COUNT_TIMEOUT_SECONDS),
            count,
        )
        self.ledger.pace(deadline, self._interval)
        body = self._call(
            request.model,
            method,
            payload,
            stage,
            min(deadline, monotonic() + timeout),
            decode,
            tokens=input_limit + output_limit,
            cost=cost,
            diagnostic=None if embedding else diagnostics,
        )
        return TransportResponse(200, body)
