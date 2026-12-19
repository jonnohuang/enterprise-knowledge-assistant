"""Scoped Anthropic generation for the private knowledge browser."""

import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from stat import S_IMODE, S_ISREG
from time import monotonic, time

from pydantic import BaseModel, ConfigDict, Field

from .anthropic_messages import MODEL, AnthropicGenerator, json_object
from .anthropic_runtime import Denied, Ledger, _sandbox_only, post_live
from .egress import CampaignFailure
from .gemini_http import _sandbox_proxy, check_curl
from .local_rag import LocalRAG
from .query import GenerationUnavailable, InvalidGeneration
from .safety import screen, screen_question
from .telemetry import event

DISCLOSURE = "eka-p2c-anthropic-public-and-synthetic-v1"
MAX_QUESTION = 500
MAX_CALLS = 2
_SOURCES = {
    "employee-knowledge": (
        "CC BY-SA 4.0",
        "GitLab and Handbook contributors",
        "https://gitlab.com/gitlab-com/content-sites/handbook/blob/",
    ),
    "wix-support": ("MIT", "Wix.com AI Research", "https://"),
}
_SENSITIVE = re.compile(
    r"(?i)\b(?:account|case|claim|booking|order|ticket|transaction|employee|customer)"
    r"\s*(?:id|number|no\.|#|:)[\s:#=-]*[\w-]{3,}|"
    r"\b(?:my|our) (?:address|email|phone number|personal details)\b|"
    r"https?://"
)


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    approval: str
    workspace: str
    terms: str
    profiles: list[str]
    expires_at: int
    max_attempts: int = Field(ge=1, le=100)


def _safe(text):
    return not screen(text) and not _SENSITIVE.search(text)


def eligible(profile, row):
    source = profile.sources.get(row["document_id"])
    policy = _SOURCES.get(profile.name)
    if source is None or policy is None or row["version_id"] != source["version"]:
        return False
    license_name, attribution, prefix = policy
    if (
        source.get("license") != license_name
        or source.get("attribution") != attribution
        or not source.get("url", "").startswith(prefix)
        or not re.fullmatch(r"[a-f0-9]{64}", source.get("content_sha256", ""))
        or source.get("scope") not in {"global", "us-employee", "public"}
    ):
        return False
    if profile.name == "wix-support" and (
        source.get("scope") != "public"
        or not re.fullmatch(
            r"https://(?:support\.wix\.com|support\.wixstudio\.com)/[^\s]+",
            source["url"],
        )
    ):
        return False
    return all(_safe(text) for text in (row["title"], *row["section"], row["excerpt"]))


def open_scope(path, *, disclosure, workspace, terms, schema=Scope, expected_sha256=None):
    details = path.lstat()
    if (
        path.resolve() != path
        or not S_ISREG(details.st_mode)
        or details.st_uid != os.geteuid()
        or S_IMODE(details.st_mode) != 0o600
        or details.st_nlink != 1
        or details.st_size > 4096
    ):
        raise ValueError("Provider approval file must be private and canonical")
    content = path.read_bytes()
    if expected_sha256 is not None and sha256(content).hexdigest() != expected_sha256:
        raise ValueError("Provider approval bytes differ from the published scope")
    scope = schema.model_validate_json(content)
    if (
        scope.approval != disclosure
        or scope.workspace != workspace
        or scope.terms != terms
        or not scope.profiles
        or set(scope.profiles) - _SOURCES.keys()
        or len(scope.profiles) != len(set(scope.profiles))
        or not time() < scope.expires_at <= time() + 7 * 86_400
    ):
        raise ValueError("Provider approval scope is unavailable")
    return scope


def screen_outbound(payload, *, public_policy=False):
    question = payload["question"]
    if (
        _SENSITIVE.search(question)
        or screen_question(question, public_policy=public_policy)
        or any(not _safe(part["search"]) for part in payload.get("parts", ()))
    ):
        raise CampaignFailure("forbidden")
    if any(
        not all(_safe(text) for text in (item["title"], *item["section"], item["text"]))
        for item in payload.get("evidence", ())
    ):
        raise CampaignFailure("forbidden")


@dataclass(frozen=True)
class PublicKnowledge:
    scope: Scope

    def _active(self):
        if time() >= self.scope.expires_at:
            raise CampaignFailure("forbidden")

    def permitted(self, profile, consent, question):
        self._active()
        if consent != [self.disclosure] or profile.name not in self.scope.profiles:
            raise CampaignFailure("forbidden")
        if len(question) > MAX_QUESTION or not _safe(question):
            raise CampaignFailure("forbidden")

    def usage_summary(self):
        self._active()
        return {
            "execution": self.mode,
            "remaining": self.remaining(),
            "typical_attempts": MAX_CALLS,
            "expires_at": datetime.fromtimestamp(self.scope.expires_at, UTC).isoformat(),
        }

    def rag(self, profile, details):
        return LocalRAG(
            self.generator(details), eligible=lambda row: eligible(profile, row), enhanced=True
        )


@dataclass(frozen=True)
class AnthropicKnowledge(PublicKnowledge):
    ledger: Ledger

    disclosure = DISCLOSURE
    mode = "anthropic"
    model_name = MODEL
    provider_name = "Anthropic"

    @classmethod
    def open(cls, path):
        try:
            _sandbox_only()
            _sandbox_proxy()
            check_curl()
            scope = open_scope(
                path,
                disclosure=DISCLOSURE,
                workspace="EKA-Dev",
                terms="standard-commercial-public-and-synthetic",
            )
            ledger = Ledger(Path.home() / ".local/share/eka/anthropic/usage.sqlite")
            ledger.status()
            return cls(scope, ledger)
        except OSError, Denied:
            raise ValueError("Anthropic scope or native proxy is unavailable") from None

    def remaining(self):
        return self.ledger.live_remaining(self.scope.max_attempts)

    def generator(self, details):
        calls = 0

        def transport(body, deadline):
            nonlocal calls
            self._active()
            if calls >= MAX_CALLS:
                raise CampaignFailure("limit")
            if monotonic() >= deadline:
                raise TimeoutError
            wire = json_object(body)
            payload = json_object(wire["messages"][0]["content"])
            screen_outbound(payload)
            try:
                slot = self.ledger.reserve_live(self.scope.max_attempts)
            except Denied:
                raise CampaignFailure("limit") from None
            calls += 1
            details.update(provider_attempts=calls, accounting="Reservation pending")
            try:
                status, raw = post_live(body, deadline)
                if status != 200:
                    event("anthropic_response", http_status=status)
                    raise Denied("Anthropic provider response unavailable")
                envelope = json_object(raw)
                received, generated, cost = self.ledger.settle(
                    envelope, slot=slot, output_limit=wire["max_tokens"]
                )
                if envelope.get("stop_reason") != "end_turn":
                    event("anthropic_response", outcome="incomplete", output_tokens=generated)
            except Denied:
                raise GenerationUnavailable("Anthropic generation failed") from None
            except ValueError:
                raise InvalidGeneration("Invalid Anthropic usage") from None
            details.update(
                input_tokens=(details["input_tokens"] or 0) + received,
                output_tokens=(details["output_tokens"] or 0) + generated,
                estimated_cost_usd=round((details["estimated_cost_usd"] or 0) + cost / 1e9, 9),
                accounting="Settled provider usage",
            )
            return raw

        return AnthropicGenerator(transport)
