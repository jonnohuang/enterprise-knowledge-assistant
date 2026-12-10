"""Exact fixture approval and canary checks before any transport call."""

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from .embeddings import MAX_BATCH
from .generation import GenerationInput

EmbeddingPurpose = Literal["document", "query"]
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

    documents: frozenset[str] = frozenset()
    questions: frozenset[str] = frozenset()
    generation_requests: frozenset[GenerationInput] = frozenset()

    def check_embedding(self, purpose: EmbeddingPurpose, texts: tuple[str, ...]) -> None:
        approved = self.documents if purpose == "document" else self.questions
        limit = MAX_BATCH if purpose == "document" else 1
        size = 1200 if purpose == "document" else 2000
        if not 1 <= len(texts) <= limit or any(
            not _safe_text(text, size) or text not in approved for text in texts
        ):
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


def _safe_text(text: str, limit: int) -> bool:
    return (
        type(text) is str
        and 1 <= len(text) <= limit
        and bool(text.strip())
        and _BLOCKED.search(unicodedata.normalize("NFKC", text)) is None
    )
