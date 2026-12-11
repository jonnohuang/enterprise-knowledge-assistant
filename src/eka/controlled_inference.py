"""Credential-free R2 policy rehearsal. Production entry points do not load this adapter."""

import json
from dataclasses import dataclass
from hashlib import sha256
from threading import Event, Lock
from time import time

from .development_quota import pacific_day, token_reserve
from .development_spend import CAP_NANO_USD, MAX_MODEL_OUTPUT, cost
from .egress import CampaignFailure
from .gemini_http import _ENDPOINT
from .hosted import EMBEDDING_PROFILE, GENERATION_MODEL, MAX_OUTPUT_TOKENS
from .safety import screen
from .sufficiency import select
from .telemetry import event

EMBED_URL = f"{_ENDPOINT}/models/{EMBEDDING_PROFILE.name}:embedContent"
GENERATE_URL = f"{_ENDPOINT}/models/{GENERATION_MODEL}:generateContent"
DISCLOSURE = "EKA R2 public-support-only Gemini disclosure v1"
_NATIVE_SAFETY = (
    "HARM_CATEGORY_HARASSMENT",
    "HARM_CATEGORY_HATE_SPEECH",
    "HARM_CATEGORY_SEXUALLY_EXPLICIT",
    "HARM_CATEGORY_DANGEROUS_CONTENT",
)


@dataclass(frozen=True)
class R2Grant:
    """Trusted rehearsal configuration, never populated from the HTTP request."""

    users: frozenset[str]
    reviewed: tuple[tuple[str, str], ...]
    expires_at: float
    carried_nano_usd: int
    per_user_attempts: int = 12
    total_attempts: int = 24

    def __post_init__(self):
        if (
            not 0 <= self.carried_nano_usd <= CAP_NANO_USD
            or not 1 <= self.per_user_attempts <= self.total_attempts
        ):
            raise ValueError("Invalid controlled inference limits")


class MockR2:
    """Exercise the policy and request ordering with a recording transport."""

    def __init__(self, grant, mock_transport, *, clock=time):
        self.grant = grant
        self.mock_transport = mock_transport
        self.clock = clock
        self.revoked = Event()
        self._flight = Lock()
        self._daily = {}
        self.accounted = grant.carried_nano_usd

    def revoke(self):
        self.revoked.set()

    def _authorized(self, user, disclosure):
        if (
            user not in self.grant.users
            or disclosure != DISCLOSURE
            or self.revoked.is_set()
            or not self.clock() < self.grant.expires_at
        ):
            raise CampaignFailure("forbidden")

    def _dispatch(self, user, disclosure, url, payload):
        self._authorized(user, disclosure)
        if url not in (EMBED_URL, GENERATE_URL):
            raise CampaignFailure("forbidden")
        day = pacific_day(self.clock())
        daily = self._daily.setdefault(day, {})
        if (
            daily.get(user, 0) >= self.grant.per_user_attempts
            or sum(daily.values()) >= self.grant.total_attempts
        ):
            raise CampaignFailure("quota")
        output_maximum = MAX_MODEL_OUTPUT + MAX_OUTPUT_TOKENS if url == GENERATE_URL else 0
        proposed = cost(token_reserve(json.dumps(payload)), output_maximum)
        if self.accounted + proposed > CAP_NANO_USD:
            raise CampaignFailure("spend_limit")
        self.accounted += proposed
        daily[user] = daily.get(user, 0) + 1
        event(
            "controlled_inference",
            outcome="reserved",
            phase="embed" if url == EMBED_URL else "generate",
        )
        return self.mock_transport(url, payload)

    def query(self, user, disclosure, question, passages, *, can_read):
        """Accept only a trusted principal and current authorized passage records."""
        self._authorized(user, disclosure)
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= len(question) <= 1000:
            raise CampaignFailure("unsafe_input")
        if screen(question):
            raise CampaignFailure("unsafe_input")
        reviewed = dict(self.grant.reviewed)

        def eligible(row):
            return (
                can_read(user, row)
                and not any(
                    screen(value) for value in (row["title"], *row["section"], row["excerpt"])
                )
                and sha256(row["excerpt"].encode()).hexdigest() == reviewed.get(row["evidence_id"])
            )

        if not self._flight.acquire(blocking=False):
            raise CampaignFailure("limit")
        try:
            current = tuple(row for row in passages if eligible(row))[:5]
            if not select(question, current):
                return ()
            self._dispatch(user, disclosure, EMBED_URL, {"question": question})
            if not all(eligible(row) for row in current):
                raise CampaignFailure("forbidden")
            draft = self._dispatch(
                user,
                disclosure,
                GENERATE_URL,
                {
                    "question": question,
                    "evidence": [
                        {"id": row["evidence_id"], "excerpt": row["excerpt"]} for row in current
                    ],
                    "safetySettings": [
                        {"category": category, "threshold": "BLOCK_MEDIUM_AND_ABOVE"}
                        for category in _NATIVE_SAFETY
                    ],
                },
            )
            self._authorized(user, disclosure)
            if (
                type(draft) is not list
                or len(draft) > 5
                or any(type(key) is not str or screen(key) for key in draft)
                or len(set(draft)) != len(draft)
            ):
                return ()
            selected = tuple(
                row for row in current if row["evidence_id"] in draft and eligible(row)
            )
            if {row["evidence_id"] for row in selected} != set(draft):
                return ()
            sufficient = select(question, selected)
            return sufficient if len(sufficient) == len(selected) else ()
        finally:
            self._flight.release()
