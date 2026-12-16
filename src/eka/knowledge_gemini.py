"""Gemini structured generation over the original EKA development project."""

import json
import os
import re
from contextlib import closing
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic

from pydantic import Field

from . import development_spend as spend
from .anthropic_runtime import Denied, _sandbox_only
from .development import DevelopmentTransport
from .egress import CampaignFailure, dispatch_guard
from .gemini_http import _ENDPOINT, _request_payload, generation_candidate
from .generation import GenerationInput
from .hosted import GenerationRequest, provider_deadline
from .ingest import digest, unique_keys
from .knowledge import ROUTINE
from .knowledge_anthropic import MAX_CALLS, PublicKnowledge, Scope, open_scope, screen_outbound
from .portfolio_r2 import SAFETY_SETTINGS

DISCLOSURE = "eka-p2c-gemini-paid-public-and-synthetic-v1"
PUBLISHED_PRICING = "https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite"
MAX_OUTPUT = 800


class GeminiScope(Scope):
    credential_binding: str = Field(pattern="^[a-f0-9]{64}$")


@dataclass(frozen=True, slots=True)
class StructuredRequest(GenerationRequest):
    schema: dict = field(repr=False)
    payload: dict = field(repr=False)


def _schema(raw):
    """Use the JSON Schema fields supported by the Gemini structured-output route."""
    definitions = raw.get("$defs", {})

    def visit(item):
        if ref := item.get("$ref"):
            return visit(definitions[ref.removeprefix("#/$defs/")])
        result = {
            key: item[key]
            for key in (
                "type",
                "enum",
                "required",
                "minimum",
                "maximum",
                "minItems",
                "maxItems",
                "additionalProperties",
            )
            if key in item
        }
        if "properties" in item:
            result["properties"] = {k: visit(v) for k, v in item["properties"].items()}
        if "items" in item:
            result["items"] = visit(item["items"])
        return result

    return visit(raw)


class GeminiStructuredTransport(DevelopmentTransport):
    attempts = 1
    observation = ContextVar("p2c_gemini_observation", default=None)

    def encode(self, request):
        if (
            type(request) is not StructuredRequest
            or request.model != ROUTINE
            or type(request.max_output_tokens) is not int
            or not 1 <= request.max_output_tokens <= MAX_OUTPUT
        ):
            raise CampaignFailure("forbidden")
        screen_outbound(request.payload)
        return _request_payload(
            request,
            generation_model=ROUTINE,
            selection_schema=_schema(request.schema),
            structured_context=request.payload,
            safety_settings=SAFETY_SETTINGS,
            thinking_level="MINIMAL",
            output_limit=request.max_output_tokens,
        )

    def verify_dispatch(self, request, url, encoded):
        if url != f"{_ENDPOINT}/models/{ROUTINE}:generateContent":
            raise CampaignFailure("forbidden")
        _, payload = self.encode(request)
        if encoded != json.dumps(payload, separators=(",", ":")):
            raise CampaignFailure("forbidden")

    def decode_generation(self, body, request, version, diagnostics):
        if type(request) is not StructuredRequest:
            raise ValueError
        draft = json.loads(
            generation_candidate(body, self.version, diagnostics), object_pairs_hook=unique_keys
        )
        usage = spend.read_usage(body, False)
        if type(draft) is not dict or usage is None:
            raise ValueError
        visible = body["usageMetadata"]["candidatesTokenCount"]
        if not 1 <= visible <= request.max_output_tokens:
            raise ValueError
        diagnostics.update(check="passed", thinking=usage[1] - visible)
        return draft, usage

    def observe(self, attempt, request, outcome, diagnostics, version):
        details = self.observation.get()
        if details is None:
            return
        with closing(self.usage.connect()) as db:
            cost, inputs, outputs = db.execute(
                "SELECT accounted, reported_input, reported_output"
                " FROM development_spend WHERE attempt_id=?",
                (attempt,),
            ).fetchone()
            spend.active(db)
        details.update(
            provider_attempts=details.get("provider_attempts", 0) + 1,
            input_tokens=(details["input_tokens"] or 0) + (inputs or 0),
            output_tokens=(details["output_tokens"] or 0) + (outputs or 0),
            thinking_tokens=(details["thinking_tokens"] or 0) + diagnostics.get("thinking", 0),
            estimated_cost_usd=round((details["estimated_cost_usd"] or 0) + cost / 1e9, 9),
            accounting=("Settled provider usage" if inputs is not None else "Reservation pending"),
        )


class GeminiStructuredGenerator:
    """The existing Gemini wire and ledger behind the structured model interface."""

    name = ROUTINE

    def __init__(self, transport, guard, details):
        self.transport = transport
        self.guard = guard
        self.details = details
        self.calls = 0

    def generate(self, instruction, payload, schema, *, max_tokens, deadline):
        self.guard()
        if self.calls >= MAX_CALLS:
            raise CampaignFailure("limit")
        self.calls += 1
        request = StructuredRequest(
            ROUTINE,
            instruction,
            GenerationInput(payload["question"], None, ()),
            max_tokens,
            schema,
            payload,
        )
        guard_token = dispatch_guard.set(self.guard)
        deadline_token = provider_deadline.set(deadline)
        observation_token = self.transport.observation.set(self.details)
        try:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("Gemini generation deadline exceeded")
            return self.transport(request, timeout_seconds=remaining).body
        finally:
            self.transport.observation.reset(observation_token)
            provider_deadline.reset(deadline_token)
            dispatch_guard.reset(guard_token)


@dataclass(frozen=True)
class GeminiKnowledge(PublicKnowledge):
    transport: GeminiStructuredTransport

    disclosure = DISCLOSURE
    mode = "gemini"
    model_name = ROUTINE
    provider_name = "Google Gemini"

    @classmethod
    def open(cls, path):
        try:
            _sandbox_only()
            scope = open_scope(
                path,
                disclosure=DISCLOSURE,
                workspace="eka-development-original",
                terms="gemini-paid-reviewed-public-and-synthetic",
                schema=GeminiScope,
            )
            credential = os.getenv("GEMINI_API_KEY", "")
            if (
                not re.fullmatch(r"sbx-cs-[A-Za-z0-9_-]{1,121}", credential)
                or digest(credential) != scope.credential_binding
            ):
                raise ValueError(
                    "The scoped original-project Docker Gemini placeholder is required"
                )
            budget = spend.CampaignBudget(
                reference="p2-c-gemini-" + digest(scope.model_dump())[:24],
                starts_at=max(spend.START, scope.expires_at - 7 * 86_400),
                expires_at=scope.expires_at,
                cap=spend.CAP_NANO_USD,
                embedding_input_rate=300,
                generation_input_rate=500,
                generation_output_rate=3000,
                tariff_record=PUBLISHED_PRICING,
            )
            state = Path.home() / ".local/share/eka/eka23-development"
            transport = GeminiStructuredTransport.from_env(
                model=ROUTINE,
                expected_version=ROUTINE,
                existing_state=state,
                require_paid=True,
                authorized_end=scope.expires_at,
                budget=budget,
            )
            runtime = cls(scope, transport)
            transport.validate_dispatch = transport.verify_dispatch
            transport.record_attempt = runtime.record_attempt
            runtime.register()
            return runtime
        except OSError, Denied, CampaignFailure:
            raise ValueError(
                "The original paid Gemini project ledger or scope is unavailable"
            ) from None

    def register(self):
        budget = self.transport.budget
        with self.transport.usage.exclusive(), closing(self.transport.usage.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not spend.active(db):
                raise CampaignFailure("spend_policy")
            db.execute(
                "INSERT OR IGNORE INTO development_spend_approval VALUES (?, ?)",
                (budget.reference, budget.binding),
            )
            budget.confirm(db)

    def _attempts(self, db):
        return db.execute(
            "SELECT count(*) FROM portfolio_scale_attempt WHERE reference=? AND phase='engineering'",
            (self.transport.budget.reference,),
        ).fetchone()[0]

    def record_attempt(self, db, attempt, _day):
        self._active()
        if self._attempts(db) >= self.scope.max_attempts:
            raise CampaignFailure("limit")
        db.execute(
            "INSERT INTO portfolio_scale_attempt VALUES (?, ?, 'engineering')",
            (attempt, self.transport.budget.reference),
        )

    def remaining(self):
        with closing(self.transport.usage.connect()) as db:
            if not spend.active(db):
                raise CampaignFailure("spend_policy")
            return max(0, self.scope.max_attempts - self._attempts(db))

    def generator(self, details):
        return GeminiStructuredGenerator(self.transport, self._active, details)
