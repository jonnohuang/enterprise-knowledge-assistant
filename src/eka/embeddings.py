"""Provider contract and deterministic synthetic embeddings."""

import hashlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from .egress import CampaignFailure, EgressDenied

MAX_BATCH = 64
MAX_DIMENSION = 4096


@dataclass(frozen=True, slots=True)
class EmbeddingProfile:
    name: str
    dimension: int
    version: str

    def __post_init__(self):
        if not all(isinstance(value, str) and value.strip() for value in (self.name, self.version)):
            raise ValueError("Embedding profile requires a name and version")
        if type(self.dimension) is not int or not 1 <= self.dimension <= MAX_DIMENSION:
            raise ValueError("Invalid embedding dimension")


@dataclass(frozen=True, slots=True)
class DocumentEmbeddingInput:
    chunk_id: str
    visibility: str = field(repr=False)
    text: str = field(repr=False)


class EmbeddingProvider(Protocol):
    @property
    def profile(self) -> EmbeddingProfile: ...

    def embed(self, texts: tuple[str, ...]) -> Sequence[Sequence[float]]: ...


class EmbeddingError(ValueError):
    """The provider failed or violated the embedding contract."""


class EmbeddingEgressDenied(EmbeddingError):
    """The embedding request did not pass outbound policy."""


def embed_normalized(
    provider: EmbeddingProvider,
    profile: EmbeddingProfile,
    texts: tuple[str, ...],
    *,
    query: bool = False,
    documents: tuple[DocumentEmbeddingInput, ...] | None = None,
):
    if not 1 <= len(texts) <= MAX_BATCH:
        raise ValueError("Invalid embedding batch size")
    try:
        if provider.profile != profile:
            raise EmbeddingError("Embedding profile changed")
        contextual = getattr(provider, "embed_documents", None) if documents is not None else None
        if contextual is not None:
            if tuple(item.text for item in documents) != texts:
                raise EmbeddingError("Embedding document context mismatch")
            vectors = contextual(documents)
        else:
            embed = getattr(provider, "embed_query", provider.embed) if query else provider.embed
            vectors = embed(texts)
        if provider.profile != profile:
            raise EmbeddingError("Embedding profile changed")
    except CampaignFailure:
        raise
    except EgressDenied:
        raise EmbeddingEgressDenied("Embedding provider failed") from None
    except Exception:
        raise EmbeddingError("Embedding provider failed") from None
    if not isinstance(vectors, Sequence) or len(vectors) != len(texts):
        raise EmbeddingError("Invalid embedding response size")
    return [normalize(vector, profile.dimension) for vector in vectors]


def normalize(vector: Sequence[float], dimension: int) -> list[float]:
    if not isinstance(vector, Sequence) or len(vector) != dimension:
        raise EmbeddingError("Invalid embedding vector dimension")
    try:
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in vector):
            raise EmbeddingError("Embedding components must be finite numbers")
    except OverflowError:
        raise EmbeddingError("Embedding component outside numeric range") from None
    scale = max(map(abs, vector))
    if not scale:
        raise EmbeddingError("Embedding vector has zero norm")
    scaled = [value / scale for value in vector]
    norm = math.hypot(*scaled)
    return [value / norm for value in scaled]


class OfflineEmbedding:
    """Stable hashed token counts for tests and offline wiring exercises."""

    profile = EmbeddingProfile("eka-hashed-tokens", 64, "1")

    def embed(self, texts: tuple[str, ...]) -> list[list[float]]:
        if not 1 <= len(texts) <= MAX_BATCH:
            raise ValueError("Invalid embedding batch size")
        vectors = []
        for value in texts:
            vector = [0.0] * self.profile.dimension
            for token in re.findall(r"\w+", value.casefold()) or [""]:
                code = hashlib.sha256(token.encode("utf-8")).digest()
                vector[int.from_bytes(code[:8]) % self.profile.dimension] += 1.0
            vectors.append(vector)
        return vectors
