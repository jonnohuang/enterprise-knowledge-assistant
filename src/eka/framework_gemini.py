"""Checked Gemini index binding and separately authorized paid wire."""

import os
import re
from contextlib import closing
from hashlib import sha256
from time import monotonic, time

from pydantic import Field

from . import development_spend as spend
from .anthropic_runtime import _sandbox_only
from .development_quota import token_reserve
from .egress import CampaignFailure
from .framework_pipeline import strict_json
from .hosted import EmbeddingRequest
from .ingest import digest
from .knowledge import ROUTINE
from .knowledge_anthropic import open_scope
from .knowledge_gemini import GeminiScope, GeminiStructuredTransport
from .portfolio_hosted import PROFILE

LIVE_DISCLOSURE = "eka-customer-framework-gemini-paid"
# This offline build has no approved live grant. A separately reviewed build
# and owner-supplied scope are required before the paid ledger or wire is opened.
APPROVED_LIVE_SCOPE_SHA256 = None


class FrameworkGeminiScope(GeminiScope):
    model: str
    embedding_revision: str
    spend_nano_usd: int = Field(gt=0)
    tariff_record: str


class GeminiIndexEmbedding:
    profile = PROFILE


class PaidGeminiWire:
    def __init__(self, path):
        if APPROVED_LIVE_SCOPE_SHA256 is None or path is None:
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
        credential = os.getenv("GEMINI_API_KEY", "")
        if (
            scope.model != ROUTINE
            or scope.embedding_revision != PROFILE.version
            or not re.fullmatch(r"sbx-cs-[A-Za-z0-9_-]{1,121}", credential)
            or digest(credential) != scope.credential_binding
        ):
            raise ValueError("Live Gemini model, embedding or credential binding changed")
        self.scope = scope
        self.path = path
        self.budget = spend.CampaignBudget(
            reference="customer-framework-" + APPROVED_LIVE_SCOPE_SHA256[:24],
            starts_at=max(spend.START, scope.expires_at - 7 * 86_400),
            expires_at=scope.expires_at,
            cap=scope.spend_nano_usd,
            embedding_input_rate=300,
            generation_input_rate=500,
            generation_output_rate=3000,
            tariff_record=scope.tariff_record,
        )
        self.transport = GeminiStructuredTransport.from_env(
            model=ROUTINE,
            expected_version=ROUTINE,
            require_paid=True,
            authorized_end=scope.expires_at,
            budget=self.budget,
            embedding_profile=PROFILE,
        )
        # Explicit paid scope registration is part of future live provisioning.
        # Opening a frontend cannot register itself as an approved campaign.
        with closing(self.transport.usage.connect()) as db:
            self.budget.confirm(db)
            if not spend.active(db):
                raise CampaignFailure("spend_policy")

    def check(self, flight):
        if (
            time() >= self.scope.expires_at
            or flight.admission.profile not in self.scope.profiles
            or sha256(self.path.read_bytes()).hexdigest() != APPROVED_LIVE_SCOPE_SHA256
        ):
            raise CampaignFailure("forbidden")

    def reserve(self, encoded, deadline, flight):
        self.check(flight)
        embedding = isinstance(flight.provider_request, EmbeddingRequest)
        model = PROFILE.name if embedding else ROUTINE
        method = "embedContent" if embedding else "generateContent"

        def record(db, attempt, _day):
            used = db.execute(
                "SELECT count(*) FROM portfolio_scale_attempt WHERE reference=?",
                (self.budget.reference,),
            ).fetchone()[0]
            if used >= self.scope.max_attempts:
                raise CampaignFailure("exhausted")
            db.execute(
                "INSERT INTO portfolio_scale_attempt VALUES (?, ?, 'engineering')",
                (attempt, self.budget.reference),
            )

        return self.transport.usage.reserve(
            model,
            method,
            deadline,
            lambda: self.check(flight),
            input_tokens=token_reserve(encoded),
            require_paid=True,
            authorized_end=self.scope.expires_at,
            record_attempt=record,
            budget=self.budget,
        )

    def send(self, attempt, url, encoded, deadline, flight, admit_wire_start):
        started = monotonic()
        status = reported = None
        outcome = "interrupted"
        try:
            self.check(flight)
            deadline = min(deadline, started + self.scope.expires_at - time())
            if monotonic() >= deadline:
                raise CampaignFailure("timeout")
            admit_wire_start(deadline)
            status, body = self.transport.wire(url, encoded, deadline)
            if status == 200:
                try:
                    reported = spend.read_usage(strict_json(body), flight.stage == "embedding")
                except ValueError, TypeError, RecursionError:
                    pass
            outcome = "ok" if reported is not None else "unknown_usage"
            return status, body
        finally:
            self.transport.usage.finish(
                attempt, started, status, outcome, {}, (None, None), None, reported
            )
