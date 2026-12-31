"""Separately scoped paid Gemini binding for the framework path."""

import os
import re
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from time import monotonic, time

from pydantic import BaseModel, ConfigDict, Field

from . import development_spend as spend
from .anthropic_runtime import _sandbox_only
from .development import DevelopmentUsage
from .development_quota import REQUEST_BYTES, ProjectQuotas, token_reserve
from .egress import CampaignFailure
from .framework_live_authorization import APPROVED_LIVE_SCOPE_SHA256, APPROVED_VERTEX_SCOPE_SHA256
from .framework_pipeline import frame_json, strict_json
from .framework_profiles import HOSTED_SHA256, LOCK_SHA256
from .gemini_http import _ENDPOINT, _sandbox_proxy, _start_paid_request, check_curl
from .hosted import EmbeddingRequest, HostedFailure
from .ingest import digest
from .knowledge import ROUTINE
from .knowledge_anthropic import open_scope
from .knowledge_gemini import MAX_OUTPUT, GeminiScope
from .portfolio_hosted import PROFILE

LIVE_DISCLOSURE = "eka-customer-framework-gemini-paid"
# The completed attempt still consumes the exact original reservation.
FULLY_RETAINED_UNKNOWN = """l.launch_state='started' AND a.elapsed_ms IS NOT NULL
    AND a.outcome IS NOT NULL AND s.reported_input IS NULL AND s.reported_output IS NULL
    AND s.accounted=s.reserved"""
PAID_LINK_SCHEMA = """
CREATE TABLE framework_paid_lease (
    reference TEXT PRIMARY KEY REFERENCES development_spend_approval(reference),
    scope_sha256 TEXT NOT NULL UNIQUE
);
CREATE TABLE framework_paid_link (
    attempt_id INTEGER PRIMARY KEY REFERENCES development_attempt(id),
    reference TEXT NOT NULL REFERENCES framework_paid_lease(reference),
    local_attempt INTEGER NOT NULL,
    request_id TEXT NOT NULL,
    stage TEXT NOT NULL CHECK (stage IN ('embedding','generation')),
    digest TEXT NOT NULL,
    binding TEXT NOT NULL,
    launch_state TEXT NOT NULL DEFAULT 'reserved'
        CHECK (launch_state IN ('reserved','launching','started','no_start')),
    UNIQUE (reference, local_attempt),
    UNIQUE (reference, request_id, stage)
);
"""


class PublicPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    surface: str = Field(pattern="^(browser|bearer)$")
    profile: str
    question: str = Field(min_length=1, max_length=500)


class FrameworkGeminiScope(GeminiScope):
    reference: str = Field(pattern=r"^customer-framework-[a-z0-9-]{8,64}$")
    runtime_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    executable: str = Field(pattern=r"^[a-f0-9]{40}$")
    index_checksums: dict[str, str]
    profile_lock: str
    model: str
    model_version: str
    embedding_revision: str
    embedding_model_version: str = PROFILE.name
    project: str
    local_state: str
    paid_state: str
    principal: str
    starts_at: int
    max_queries: int = Field(ge=1, le=4)
    max_wire_starts: int = Field(ge=1, le=8)
    incremental_nano_usd: int = Field(gt=0, le=1_000_000_000)
    cumulative_nano_usd: int = Field(gt=0, le=spend.CAP_NANO_USD)
    embedding_input_rate: int
    generation_input_rate: int
    generation_output_rate: int
    tariff_record: str
    billed_output_limit: int = Field(ge=1, le=spend.MAX_MODEL_OUTPUT)
    prompts: list[PublicPrompt]

    @property
    def resource_based(self):
        return False

    @property
    def grounded_qa(self):
        return False

    @property
    def retains_completed_unknown(self):
        return False

    @property
    def allow_repeats(self):
        return False

    @property
    def bound_query_limit(self):
        return self.max_queries

    @property
    def structured_request_bytes(self):
        return REQUEST_BYTES

    def budget_type(self):
        return FrameworkGeminiBudget

    def allows_surface(self, surface):
        return any(item.surface == surface for item in self.prompts)

    def valid_admission(self):
        return (
            0 < self.expires_at - self.starts_at <= 3600
            and 1 <= self.max_attempts <= 8
            and self.max_wire_starts <= self.max_attempts
            and 0 < len(self.prompts) <= self.max_queries
        )


class FrameworkPaidUsage(DevelopmentUsage):
    def _wait_seconds(self, db, model, input_tokens, now):
        if super()._wait_seconds(db, model, input_tokens, now) > 0:
            raise CampaignFailure("quota")
        return 0


def valid_generation_version(value):
    return isinstance(value, str) and bool(
        re.fullmatch(re.escape(ROUTINE) + r"(?:-[a-z0-9.:-]{1,48})?", value)
    )


class FrameworkGeminiBudget(spend.CampaignBudget):
    def output_reservation(self, model, billed_limit):
        return billed_limit + MAX_OUTPUT


class GeminiIndexEmbedding:
    profile = PROFILE


def runtime_sha256():
    """Bind application source and UI. The separately pinned grant is checked independently."""
    root = Path(__file__).parent
    paths = sorted((*root.glob("*.py"), *(root / "ui").glob("*.*")))
    hashes = [
        (str(path.relative_to(root)), sha256(path.read_bytes()).hexdigest())
        for path in paths
        if path.name != "framework_live_authorization.py"
    ]
    return sha256(frame_json(hashes).encode()).hexdigest()


class PaidGeminiWire:
    disclosure = LIVE_DISCLOSURE
    provider_name = "Google Gemini"
    execution = "framework-gemini-live"
    usage_provider = "gemini"

    @property
    def link_table(self):
        return "framework_paid_link"

    @property
    def generation_stages(self):
        return ("generation",)

    def request_url(self, model, method):
        return f"{_ENDPOINT}/models/{model}:{method}"

    def embedding_payload(self, data):
        return data

    def read_usage(self, data, embedding):
        return spend.read_usage(data, embedding)

    @classmethod
    def open(cls, path):
        if (
            APPROVED_VERTEX_SCOPE_SHA256 is not None
            or APPROVED_LIVE_SCOPE_SHA256 is None
            or path is None
        ):
            raise ValueError("No live Gemini grant is published for this framework build")
        _sandbox_only()
        scope = open_scope(
            path,
            disclosure=LIVE_DISCLOSURE,
            workspace="eka-development-original",
            terms="gemini-paid-reviewed-public-and-synthetic",
            schema=FrameworkGeminiScope,
            expected_sha256=APPROVED_LIVE_SCOPE_SHA256,
        )
        shared = Path.home() / ".local/share/eka/eka23-development"
        credential = os.getenv("GEMINI_API_KEY", "")
        if (
            Path(scope.paid_state) != shared.resolve()
            or scope.project != "eka-development-original"
            or len({(item.surface, item.profile) for item in scope.prompts}) != len(scope.prompts)
            or not re.fullmatch(r"sbx-cs-[A-Za-z0-9_-]{1,121}", credential)
            or digest(credential) != scope.credential_binding
        ):
            raise ValueError("Live Gemini project ledger or credential binding changed")
        _sandbox_proxy()
        check_curl()

        def start(url, encoded, deadline, dispatch):
            return _start_paid_request(url, credential, encoded, deadline, dispatch)

        return cls(
            scope,
            path,
            APPROVED_LIVE_SCOPE_SHA256,
            FrameworkPaidUsage(shared, require_existing=True),
            start,
        )

    def index_binding(self):
        return PROFILE.version, {name: HOSTED_SHA256.get(name) for name in self.scope.profiles}

    def __init__(self, scope, path, scope_digest, usage, start):
        self.scope = scope
        self.path = path
        self.scope_digest = scope_digest
        self.usage = usage
        self.start = start
        self.processing = self.disclosure + ":" + scope_digest[:24]
        self.prompts = {(item.surface, item.profile, item.question) for item in scope.prompts}
        embedding_revision, index_checksums = self.index_binding()
        if (
            scope.runtime_sha256 != runtime_sha256()
            or scope.model != ROUTINE
            or not self._valid_generation_scope()
            or scope.embedding_revision != embedding_revision
            or not re.fullmatch(
                re.escape(PROFILE.name) + r"(?:-[a-z0-9.:-]{1,48})?", scope.embedding_model_version
            )
            or scope.index_checksums != index_checksums
            or scope.profile_lock != LOCK_SHA256
            or not scope.valid_admission()
            or len(self.prompts) != len(scope.prompts)
            or any(item.profile not in scope.profiles for item in scope.prompts)
        ):
            raise ValueError("Live Gemini executable, model, index or lease binding changed")
        self.budget = scope.budget_type()(
            reference=scope.reference,
            starts_at=scope.starts_at,
            expires_at=scope.expires_at,
            cap=scope.cumulative_nano_usd,
            embedding_input_rate=scope.embedding_input_rate,
            generation_input_rate=scope.generation_input_rate,
            generation_output_rate=scope.generation_output_rate,
            tariff_record=scope.tariff_record,
        )
        self.active()
        with closing(self.usage.connect()) as db:
            self.budget.confirm(db)
            if db.execute(
                "SELECT scope_sha256 FROM framework_paid_lease WHERE reference=?",
                (self.budget.reference,),
            ).fetchone() != (scope_digest,) or not spend.active(db):
                raise CampaignFailure("spend_policy")

    def _valid_generation_scope(self):
        return valid_generation_version(self.scope.model_version)

    def active(self):
        try:
            unchanged = sha256(self.path.read_bytes()).hexdigest() == self.scope_digest
        except OSError:
            unchanged = False
        if not (unchanged and self.scope.starts_at <= time() < self.scope.expires_at):
            raise CampaignFailure("forbidden")

    def allow(self, surface, profile, principal, question):
        self.active()
        if (surface, profile, question) not in self.prompts or principal != self.scope.principal:
            raise CampaignFailure("forbidden")

    def _billed_model_limit(self, db):
        row = db.execute(
            "SELECT token_limit FROM development_billed_output_limit WHERE model=?",
            (ROUTINE,),
        ).fetchone()
        return row[0] if row is not None else None

    def worst_case_query(self):
        embedding = token_reserve(" " * REQUEST_BYTES)
        structured = token_reserve(" " * self.scope.structured_request_bytes)
        return embedding * self.budget.embedding_input_rate + len(self.generation_stages) * (
            structured * self.budget.generation_input_rate
            + self.budget.output_reservation(ROUTINE, self.scope.billed_output_limit)
            * self.budget.generation_output_rate
        )

    def _usage_totals(self, db):
        if not spend.active(db) or self._billed_model_limit(db) != self.scope.billed_output_limit:
            raise CampaignFailure("spend_model_unverified")
        return db.execute(
            f"""SELECT count(*), coalesce(sum(l.launch_state IN ('launching','started')),0),
                      coalesce(sum(l.launch_state='started'),0),
                      coalesce(sum(s.accounted),0),
                      coalesce(sum(CASE WHEN l.launch_state IN ('launching','started')
                           AND s.reported_input IS NULL
                           AND NOT (? AND coalesce(({FULLY_RETAINED_UNKNOWN}),0))
                           THEN 1 ELSE 0 END),0)
               FROM {self.link_table} l JOIN development_spend s USING(attempt_id)
               JOIN development_attempt a ON a.id=l.attempt_id
               WHERE l.reference=?""",
            (self.scope.retains_completed_unknown, self.budget.reference),
        ).fetchone()

    def remaining(self, db=None, *, preflight=False, pending=0):
        self.active()
        if self.scope.resource_based:
            return None
        if db is None:
            with closing(self.usage.connect()) as current:
                return self.remaining(current, preflight=preflight, pending=pending)
        used, starts, _, accounted, unknown = self._usage_totals(db)
        available = self._available_spend(db, accounted, pending)
        if unknown or available <= 0:
            return 0
        if preflight and available < self.worst_case_query():
            return 0
        return self._count_capacity(used, starts)

    def resource_usage(self):
        self.active()
        with closing(self.usage.connect()) as db, db:
            db.execute("BEGIN")
            used, launched, starts, accounted, unknown = self._usage_totals(db)
            remaining = self._count_capacity(used, launched)
            needed = 1 + len(self.generation_stages)
            reason = None
            if unknown:
                reason = "unknown_usage"
            elif self._available_spend(db, accounted, 0) < self.worst_case_query():
                reason = "spend_limit"
            elif remaining is not None and remaining < needed:
                reason = "exhausted"
            else:
                quotas = ProjectQuotas.load(self.usage.path.parent)
                now = time()
                # Rolling request and token quotas are checked atomically
                # against each stage's actual wire reservation.
                for model, count in ((PROFILE.name, 1), (ROUTINE, len(self.generation_stages))):
                    daily = quotas.daily_snapshot(db, model, now)["remaining"]
                    if daily is not None and daily < count:
                        reason = "quota"
                        break
            usage = {
                "provider_starts": starts,
                "accounted_nano_usd": accounted,
                "capacity_reason": reason,
            }
            if remaining is not None:
                usage["remaining_provider_starts"] = remaining
            return usage

    def _count_capacity(self, attempts, starts):
        if self.scope.max_wire_starts is None:
            return None
        return max(0, min(self.scope.max_attempts - attempts, self.scope.max_wire_starts - starts))

    def _can_reserve(self, db, pending=0, *, required=1):
        if not self.scope.resource_based:
            return bool(self.remaining(db, pending=pending))
        self.active()
        attempts, starts, _, accounted, unknown = self._usage_totals(db)
        remaining = self._count_capacity(attempts, starts)
        return (
            not unknown
            and (remaining is None or remaining >= required)
            and self._available_spend(db, accounted, pending) > 0
        )

    def _available_spend(self, db, accounted, pending):
        total = db.execute("SELECT coalesce(sum(accounted),0) FROM development_spend").fetchone()[0]
        return min(self.scope.incremental_nano_usd - accounted, self.budget.cap - total + pending)

    def _bound_request(self, flight, url, encoded):
        is_embedding = isinstance(flight.provider_request, EmbeddingRequest)
        model, method = (
            (PROFILE.name, "embedContent") if is_embedding else (ROUTINE, "generateContent")
        )
        limit = REQUEST_BYTES if is_embedding else self.scope.structured_request_bytes
        if (
            url != self.request_url(model, method)
            or flight.provider_request.model != model
            or flight.stage not in (("embedding",) if is_embedding else self.generation_stages)
            or flight.digest != sha256(encoded.encode()).hexdigest()
            or len(encoded.encode()) > limit
            or (not is_embedding and flight.provider_request.max_output_tokens > MAX_OUTPUT)
        ):
            raise CampaignFailure("forbidden")
        return model, method

    def _link(self, flight):
        return (
            self.budget.reference,
            flight.attempt,
            flight.request_id,
            flight.stage,
            flight.digest,
            flight.binding,
        )

    def reserve(self, url, encoded, deadline, flight, guard):
        model, method = self._bound_request(flight, url, encoded)
        guard()
        required = 1 + len(self.generation_stages) if flight.stage == "embedding" else 1
        with closing(self.usage.connect()) as db:
            if not self._can_reserve(db, required=required):
                raise CampaignFailure("exhausted")

        def record(db, attempt, _day):
            # reserve() creates the billed hold in this same IMMEDIATE transaction.
            self.active()
            hold = db.execute(
                "SELECT accounted FROM development_spend WHERE attempt_id=?", (attempt,)
            ).fetchone()
            if hold is None or not self._can_reserve(db, pending=hold[0], required=required):
                raise CampaignFailure("exhausted")
            spent = db.execute(
                f"""SELECT coalesce(sum(s.accounted),0) FROM {self.link_table} l
                   JOIN development_spend s USING(attempt_id) WHERE l.reference=?""",
                (self.budget.reference,),
            ).fetchone()[0]
            needed = (
                self.worst_case_query()
                if (self.scope.resource_based or getattr(self.scope, "product_recovery", False))
                and flight.stage == "embedding"
                else hold[0]
            )
            if needed > self._available_spend(db, spent, hold[0]):
                raise CampaignFailure("spend_limit")
            if flight.stage in self.generation_stages:
                self._check_generation_admission(db)
            self._check_stage_predecessor(db, flight)
            try:
                db.execute(
                    f"""INSERT INTO {self.link_table}
                        (attempt_id, reference, local_attempt, request_id, stage, digest, binding)
                        VALUES (?,?,?,?,?,?,?)""",
                    (attempt, *self._link(flight)),
                )
            except sqlite3.IntegrityError:
                raise CampaignFailure("forbidden") from None

        return self.usage.reserve(
            model,
            method,
            deadline,
            guard,
            input_tokens=token_reserve(encoded),
            require_paid=True,
            authorized_end=self.scope.expires_at,
            record_attempt=record,
            budget=self.budget,
        )

    def transition(self, attempt, flight, previous, current):
        with closing(self.usage.connect()) as db, db:
            changed = db.execute(
                f"""UPDATE {self.link_table} SET launch_state=? WHERE attempt_id=?
                   AND reference=? AND local_attempt=? AND request_id=? AND stage=?
                   AND digest=? AND binding=? AND launch_state=?
                   AND EXISTS (SELECT 1 FROM development_spend WHERE attempt_id=? AND reported_input IS NULL)""",
                (current, attempt, *self._link(flight), previous, attempt),
            ).rowcount
            if changed != 1:
                raise CampaignFailure("forbidden")

    def _check_stage_predecessor(self, db, flight):
        pass

    def _check_generation_admission(self, db):
        # Fixed-version grants need no learned-version admission gate.
        pass

    def _check_reply_version(self, data, stage, attempt):
        if type(data) is not dict:
            raise CampaignFailure("protocol")
        expected = (
            self.scope.embedding_model_version if stage == "embedding" else self.scope.model_version
        )
        # embedContent may omit a version. The exact endpoint, model, dimension
        # and index revision are still bound at startup and before dispatch.
        version = data.get("modelVersion", expected if stage == "embedding" else None)
        if version != expected:
            raise CampaignFailure("protocol")

    def send(self, attempt, url, encoded, deadline, flight, dispatch):
        started = monotonic()
        status = reported = version = None
        outcome = "interrupted"
        try:
            self._bound_request(flight, url, encoded)
            self.active()
            deadline = min(deadline, monotonic() + self.scope.expires_at - time())
            with self.usage.exclusive():
                pending = self.start(url, encoded, deadline, dispatch)
                status, body = pending.finish()
            if status == 200:
                try:
                    data = strict_json(body)
                    reported = self.read_usage(data, flight.stage == "embedding")
                except ValueError, TypeError, RecursionError:
                    pass
                if reported is None:
                    raise CampaignFailure("protocol")
                version = self._check_reply_version(data, flight.stage, attempt)
            outcome = "ok" if reported is not None else "unknown_usage"
        except (CampaignFailure, HostedFailure) as exc:
            outcome = exc.reason
            raise
        finally:
            self.usage.finish(
                attempt, started, status, outcome, {}, (None, None), version, reported
            )
        with closing(self.usage.connect()) as db:
            spend.active(db)
        return status, body
