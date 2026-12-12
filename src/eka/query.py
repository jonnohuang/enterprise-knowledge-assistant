"""Authorized, extractive grounded generation for the offline query boundary."""

from dataclasses import dataclass
from typing import Literal, cast
from uuid import uuid4

from .egress import CampaignFailure, EgressDenied
from .embeddings import EmbeddingProvider
from .generation import (
    AbstentionReason,
    GenerationInput,
    GenerationProvider,
    SourceExcerpt,
)
from .retrieval import RetrievalStrategy, VectorStore, query_inputs
from .safety import evidence_is_safe, screen
from .telemetry import event, stage

CONTEXT_CHUNKS = 8
CONTEXT_CHARACTERS = 6000
MAX_CLAIMS = 5
_REASONS = (
    "insufficient_evidence",
    "ambiguous_firmware",
    "conflicting_evidence",
    "unverified_grounding",
)


@dataclass(frozen=True)
class Claim:
    text: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    document_id: str
    version_id: str
    title: str
    section: tuple[str, ...]
    start_line: int
    end_line: int
    excerpt: str
    url: str


def evidence_payload(row) -> Evidence:
    return Evidence(
        row["evidence_id"],
        row["document_id"],
        row["version_id"],
        row["title"],
        tuple(row["section"]),
        row["start_line"],
        row["end_line"],
        row["excerpt"],
        f"/v1/evidence/{row['evidence_id']}",
    )


@dataclass(frozen=True)
class QueryResult:
    request_id: str
    status: Literal["answered", "abstained"]
    claims: tuple[Claim, ...]
    evidence: tuple[Evidence, ...]
    abstention_reason: AbstentionReason | None


class GenerationUnavailable(RuntimeError):
    """The generator failed to provide a result."""


class GenerationEgressDenied(GenerationUnavailable):
    """The generation request did not pass outbound policy."""


class InvalidGeneration(RuntimeError):
    """The generator returned an unusable protocol response."""


def _validate_draft(raw: object) -> tuple[tuple[Claim, ...], AbstentionReason | None]:
    if type(raw) is not dict or raw.keys() != {
        "claims",
        "abstention_reason",
        "finish_reason",
        "output_tokens",
    }:
        raise InvalidGeneration("Invalid generation response")
    claims, reason = raw["claims"], raw["abstention_reason"]
    usage, finish = raw["output_tokens"], raw["finish_reason"]
    if (
        type(finish) is not str
        or finish != "stop"
        or (usage is not None and (type(usage) is not int or usage < 0))
        or type(claims) is not list
        or len(claims) > MAX_CLAIMS
        or (reason is not None and (type(reason) is not str or reason not in _REASONS))
        or bool(claims) != (reason is None)
    ):
        raise InvalidGeneration("Invalid generation response")
    validated = []
    for item in claims:
        if type(item) is not dict or item.keys() != {"text", "evidence_ids"}:
            raise InvalidGeneration("Invalid generation claim")
        text, ids = item["text"], item["evidence_ids"]
        if (
            type(text) is not str
            or not 1 <= len(text) <= CONTEXT_CHARACTERS
            or not text.strip()
            or type(ids) is not list
            or not 1 <= len(ids) <= CONTEXT_CHUNKS
            or any(type(key) is not str or len(key) != 64 for key in ids)
            or len(set(ids)) != len(ids)
        ):
            raise InvalidGeneration("Invalid generation claim")
        validated.append(Claim(text, tuple(ids)))
    return tuple(validated), cast("AbstentionReason | None", reason)


class QueryService:
    def __init__(
        self,
        store: VectorStore,
        embedding: EmbeddingProvider,
        generation: GenerationProvider,
        *,
        top_k: int = CONTEXT_CHUNKS,
        device_aware: bool = False,
        strategy: RetrievalStrategy = RetrievalStrategy.DENSE,
        context_limit: int | None = None,
    ):
        self._store = store
        self._embedding = embedding
        self._generation = generation
        self._top_k = top_k
        self._device_aware = device_aware
        self._strategy = strategy
        self._context_limit = context_limit

    def query(
        self,
        principal_id: str,
        question: str,
        *,
        firmware: str | None = None,
        grounded_generation=None,
        on_context=None,
        order_context=None,
    ) -> QueryResult:
        """Run a read-only query for a principal resolved by trusted server code."""
        question = query_inputs(question, firmware)
        with stage("retrieval", top_k=self._top_k) as metrics:
            if self._device_aware:
                from .reranking import device_rank
                from .retrieval import MAX_TOP_K

                build, hits = self._store.search_snapshot(
                    principal_id,
                    question,
                    self._embedding,
                    firmware=firmware,
                    top_k=MAX_TOP_K,
                    strategy="rrf",
                )
                hits = device_rank(question, hits)[0][: self._top_k]
            else:
                build, hits = self._store.search_snapshot(
                    principal_id,
                    question,
                    self._embedding,
                    firmware=firmware,
                    top_k=self._top_k,
                    strategy=self._strategy,
                )
            if order_context is not None:
                hits = order_context(question, hits)
            metrics["hits"] = len(hits)
            if build is not None:
                metrics["index_generation"] = build.index_generation
        return self.answer_from_snapshot(
            principal_id,
            question,
            firmware,
            build,
            hits,
            grounded_generation=grounded_generation,
            on_context=on_context,
        )

    def answer_from_snapshot(
        self,
        principal_id,
        question,
        firmware,
        build,
        hits,
        *,
        grounded_generation=None,
        on_context=None,
    ):
        """Generate from a trusted ranked or curated snapshot with current authorization."""
        request_id = str(uuid4())
        if build is None:
            event("query_outcome", result="abstained", reason="insufficient_evidence")
            return QueryResult(request_id, "abstained", (), (), "insufficient_evidence")

        selected = []
        remaining = CONTEXT_CHARACTERS
        for hit in hits:
            if len(selected) == self._context_limit:
                break
            size = len(hit["excerpt"])
            if size <= remaining:
                selected.append(hit["evidence_id"])
                remaining -= size
        snapshot = self._store.revalidate(principal_id, build, tuple(selected), firmware=firmware)
        rows = [row for row in snapshot if evidence_is_safe(row)]
        if len(rows) != len(snapshot):
            event("context_safety", blocked_count=len(snapshot) - len(rows))
        if on_context is not None:
            on_context(rows)
        if not rows and grounded_generation is None:
            event("query_outcome", result="abstained", reason="insufficient_evidence")
            return QueryResult(request_id, "abstained", (), (), "insufficient_evidence")

        sources = {row["evidence_id"]: row["excerpt"] for row in rows}
        request = GenerationInput(
            question,
            firmware,
            tuple(SourceExcerpt(key, excerpt) for key, excerpt in sources.items()),
        )
        try:
            with stage(
                "generation", context_chunks=len(rows), context_chars=CONTEXT_CHARACTERS - remaining
            ):
                raw = (
                    self._generation.generate(request)
                    if grounded_generation is None
                    else grounded_generation(request, rows)
                )
        except CampaignFailure:
            raise
        except EgressDenied:
            raise GenerationEgressDenied("Generation provider failed") from None
        except Exception:
            raise GenerationUnavailable("Generation provider failed") from None

        with stage("validation") as metrics:
            claims, reason = _validate_draft(raw)
            unsafe_output = any(screen(claim.text) for claim in claims)
            if unsafe_output or any(
                sources.get(key) != claim.text for claim in claims for key in claim.evidence_ids
            ):
                reason = "unverified_grounding"

            # Recheck all context, including evidence that may have informed an abstention.
            current = self._store.revalidate(
                principal_id, build, tuple(selected), firmware=firmware
            )
            cited = {key for claim in claims for key in claim.evidence_ids}
            approved = {row["evidence_id"]: row for row in rows}
            evidence = tuple(row for row in current if row["evidence_id"] in cited)
            if any(row != approved.get(row["evidence_id"]) for row in evidence):
                reason = "unverified_grounding"
            metrics["grounding"] = reason or "cited"
            metrics["claims"] = len(claims)
            metrics["unsafe_output"] = int(unsafe_output)
        event("query_outcome", result="abstained" if reason else "answered", reason=reason)
        if reason is not None:
            return QueryResult(request_id, "abstained", (), (), reason)

        return QueryResult(
            request_id, "answered", claims, tuple(evidence_payload(row) for row in evidence), None
        )
