"""Exact fixture approval and canary checks before any transport call."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .generation import GenerationInput
from .safety import screen

dispatch_guard: ContextVar[Callable[[], None] | None] = ContextVar("dispatch_guard", default=None)

if TYPE_CHECKING:
    from .embeddings import DocumentEmbeddingInput

_BLOCKED = re.compile(
    r"credential.canary|pii.canary|bearer\s+\S|-----begin [\w ]*private key-----|"
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|"
    r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|aster-override-42",
    re.IGNORECASE,
)


class EgressDenied(ValueError):
    """Fixed denial without content or matched patterns."""


@dataclass(frozen=True, slots=True)
class SyntheticEgressPolicy:
    """Approvals come from trusted fixture code, scoped to one evaluation run."""

    documents: frozenset[DocumentEmbeddingInput] = field(default=frozenset(), repr=False)
    questions: frozenset[str] = field(default=frozenset(), repr=False)
    generation_requests: frozenset[GenerationInput] = field(default=frozenset(), repr=False)

    def check_documents(self, documents: tuple[DocumentEmbeddingInput, ...]) -> None:
        from .embeddings import MAX_BATCH

        if not 1 <= len(documents) <= MAX_BATCH or any(
            not _safe_text(item.text, 1200) or item not in self.documents for item in documents
        ):
            raise EgressDenied("Synthetic egress denied")

    def check_question(self, texts: tuple[str, ...]) -> None:
        if len(texts) != 1 or not _safe_text(texts[0], 2000) or texts[0] not in self.questions:
            raise EgressDenied("Synthetic egress denied")

    def check_generation(self, request: GenerationInput) -> None:
        if (
            not _safe_text(request.question, 2000)
            or request.question not in self.questions
            or (request.firmware is not None and not _safe_text(request.firmware, 64))
            or not 1 <= len(request.evidence) <= 8
            or any(
                not _safe_text(item.excerpt, 1200)
                or not re.fullmatch(r"[0-9a-f]{64}", item.evidence_id)
                for item in request.evidence
            )
            or sum(len(item.excerpt) for item in request.evidence) > 6000
            or request not in self.generation_requests
        ):
            raise EgressDenied("Synthetic egress denied")


class CampaignFailure(RuntimeError):
    """Redacted outcome propagated across application provider boundaries."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__("Hosted campaign request failed")


def _safe_text(text: str, limit: int) -> bool:
    return (
        type(text) is str
        and 1 <= len(text) <= limit
        and bool(text.strip())
        and _BLOCKED.search(unicodedata.normalize("NFKC", text)) is None
        and screen(text) is None
    )
