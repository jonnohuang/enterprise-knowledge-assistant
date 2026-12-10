"""Frozen synthetic approvals and provider wiring for the EKA hosted campaign."""

import json
import os
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import monotonic

from .corpus import _prepare, _principal_params
from .egress import CampaignFailure, SyntheticEgressPolicy, _safe_text, dispatch_guard
from .embeddings import DocumentEmbeddingInput, EmbeddingProfile
from .generation import GenerationInput, SourceExcerpt
from .hosted import (
    EMBEDDING_PROFILE,
    GENERATION_MODEL,
    MAX_OUTPUT_TOKENS,
    GeminiEmbedding,
    GeminiGeneration,
    provider_deadline,
)
from .ingest import canonical_json, open_manifest
from .retrieval import IndexUnavailable, VectorStore, indexed_evidence_id

FIXTURES = Path(__file__).resolve().parents[2] / "evaluation" / "hosted-r1"
HOSTED_QUERY_SECONDS = 60
TOP_K = 5
PROFILE = EmbeddingProfile(EMBEDDING_PROFILE.name, EMBEDDING_PROFILE.dimension, "hosted-r1")
RATES = (150, 250, 1500)  # nano-USD, inherited EKA 2.2 planning rates
EMBED_INPUT = 256
GEN_INPUT = 2048
CASE_TIMEOUT_SECONDS = 120
COUNT_TIMEOUT_SECONDS = 5
MIN_ATTEMPT_INTERVAL_SECONDS = 6


@dataclass(frozen=True)
class LiveAllowance:
    reference: str
    manifest_sha256: str
    ledger_path: Path
    ledger_id: str


# Bind the approved manifest to its pre-initialized ledger in a reviewed activation change.
LIVE_ALLOWANCE: LiveAllowance | None = LiveAllowance(
    reference="EAEP-2026-12-09-EKA23-CAMPAIGN-R1",
    manifest_sha256="186399f25de6f65acfacc20eb0f324352f000dc9fbcf745396a7f0c23f8ebbd0",
    ledger_path=Path("/home/agent/.local/share/eka/eka23-campaign-r1/usage.db"),
    ledger_id="1e1f3f7007774d43a8bddd206bedb49a",
)


def fixture_hashes(root):
    paths = sorted([*root.glob("*.jsonl"), root / "rubric.md", *root.joinpath("corpus").iterdir()])
    return {
        path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest() for path in paths
    }


@dataclass(frozen=True)
class Case:
    id: str
    split: str
    principal: str
    question: str
    firmware: str | None

    @classmethod
    def from_row(cls, row):
        return cls(*(row[key] for key in ("id", "split", "principal", "question", "firmware")))


class Campaign:
    """Approval inputs originate in the frozen corpus and case catalog."""

    def __init__(self, root: Path = FIXTURES):
        self.root = root
        manifest_bytes = (root / "campaign.json").read_bytes()
        self.manifest_hash = sha256(manifest_bytes).hexdigest()
        self.manifest = json.loads(manifest_bytes)
        self.hashes = fixture_hashes(root)
        if self.hashes != self.manifest["fixtures"]:
            raise ValueError("Campaign fixture hash mismatch")

        with open_manifest(root / "corpus") as (root_fd, _, entries):
            self.corpus = [
                {**entry, "chunks": _prepare(root_fd, entry)[3]}
                for entry in entries
                if entry["state"] == "active" and entry["visibility"]["scope"] != "deny"
            ]
        self.cases = {
            split: [
                json.loads(line)
                for line in (root / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            for split in ("development", "holdout")
        }
        self.approvals = {Case.from_row(row) for cases in self.cases.values() for row in cases}
        self.documents = frozenset(
            DocumentEmbeddingInput(
                chunk["chunk_id"], canonical_json(doc["visibility"]), chunk["text"]
            )
            for doc in self.corpus
            for chunk in doc["chunks"]
        )
        self._document_policy = SyntheticEgressPolicy(documents=self.documents)
        self._approved = ContextVar("approved_case", default=None)

    def allowed_context(self, case: Case, build):
        params = _principal_params(case.principal)
        groups = json.loads(params["groups"])
        return {
            SourceExcerpt(
                indexed_evidence_id(
                    build.namespace,
                    build.corpus_generation,
                    build.index_generation,
                    chunk["chunk_id"],
                ),
                chunk["text"],
            ): doc["document_id"]
            for doc in self.corpus
            if doc["tenant_id"] == params["tenant"]
            and (not doc["firmware"] or case.firmware in doc["firmware"])
            and (
                doc["visibility"]["scope"] == "tenant"
                or bool(set(doc["visibility"].get("groups", [])) & set(groups))
            )
            for chunk in doc["chunks"]
        }

    @contextmanager
    def scope(self, case: Case, build, deadline: float, guard):
        if case not in self.approvals:
            raise CampaignFailure("forbidden")
        token = self._approved.set((case, self.allowed_context(case, build)))
        time_token = provider_deadline.set(deadline)
        guard_token = dispatch_guard.set(guard)
        try:
            yield
        finally:
            dispatch_guard.reset(guard_token)
            provider_deadline.reset(time_token)
            self._approved.reset(token)

    def check_documents(self, documents):
        self._document_policy.check_documents(documents)

    def check_question(self, texts):
        scope = self._approved.get()
        if scope is None or texts != (scope[0].question,) or not _safe_text(texts[0], 1200):
            raise CampaignFailure("forbidden")

    def check_generation(self, request: GenerationInput):
        self.check_question((request.question,))
        case, allowed = self._approved.get()
        if (
            request.firmware != case.firmware
            or not 1 <= len(request.evidence) <= TOP_K
            or len(set(request.evidence)) != len(request.evidence)
            or any(
                source not in allowed or not _safe_text(source.excerpt, 1200)
                for source in request.evidence
            )
            or sum(len(source.excerpt) for source in request.evidence) > 6000
        ):
            raise CampaignFailure("security")

    def plan(self):
        docs = len(self.documents)
        questions = len(self.approvals) + len(self.cases["development"])
        # Retrieval-only and end-to-end reuse one fenced ranking per case.
        embeddings = docs + questions + 1
        generations = questions * 2 + 1
        spend = embeddings * EMBED_INPUT * RATES[0] + generations * (
            GEN_INPUT * RATES[1] + MAX_OUTPUT_TOKENS * RATES[2]
        )
        return {
            "document_embeddings": docs,
            "query_embeddings": questions + 1,
            "generations": generations,
            "token_counts": embeddings + generations,
            "attempts": 2 * (embeddings + generations),
            "reserved_tokens": embeddings * EMBED_INPUT
            + generations * (GEN_INPUT + MAX_OUTPUT_TOKENS),
            "reserved_nano_usd": spend,
        }

    def verify_index(self, store, embedding):
        build = store.current_build(embedding)
        if (
            store.index_document_inputs() != self.documents
            or store.current_build(embedding) != build
        ):
            raise IndexUnavailable("Campaign index is incompatible")
        return build


class CampaignEmbedding(GeminiEmbedding):
    document_batch_size = 1

    def embed_documents(self, documents):
        self.policy.check_documents(documents)
        return [self._embed("RETRIEVAL_DOCUMENT", (item.text,))[0] for item in documents]


class HostedRuntime:
    def __init__(self, campaign: Campaign, transport, *, live=False):
        self.campaign = campaign
        self.transport = transport
        profile = (
            PROFILE if live else EmbeddingProfile(PROFILE.name, PROFILE.dimension, "hosted-r1-mock")
        )
        self.embedding = CampaignEmbedding(transport, campaign, profile)
        self.generation = GeminiGeneration(transport, campaign)

    @classmethod
    def from_env(cls):
        from .campaign_transport import CampaignTransport, UsageLedger

        campaign = Campaign(Path(os.environ.get("EKA_CAMPAIGN_ROOT", FIXTURES)))
        allowance = LIVE_ALLOWANCE
        if (
            allowance is None
            or not allowance.reference
            or campaign.manifest_hash != allowance.manifest_sha256
        ):
            raise ValueError("Hosted campaign authorization is required")
        if (
            campaign.manifest["budget"] != campaign.plan()
            or campaign.manifest["limits"]["minimum_attempt_spacing_seconds"]
            != MIN_ATTEMPT_INTERVAL_SECONDS
        ):
            raise ValueError("Hosted campaign budget or cadence is invalid")
        # The proxy placeholder is the only supported credential route.
        ledger = UsageLedger.open_approved(allowance.ledger_path, campaign, allowance.ledger_id)
        transport = CampaignTransport.live(
            ledger,
            os.environ.get("GEMINI_API_KEY", ""),
        )
        return cls(campaign, transport, live=True)

    def index(self, database: Path):
        with VectorStore(database) as store:
            try:
                return self.campaign.verify_index(store, self.embedding).index_generation
            except IndexUnavailable:
                if store.generation:
                    raise ValueError(
                        "Campaign indexing requires a fresh or compatible database"
                    ) from None
            self.transport.ledger.claim("index")
            generation = store.publish(self.campaign.root / "corpus", expected_generation=0)
            if store.index_document_inputs() != self.campaign.documents:
                self.transport.ledger.stop()
                raise CampaignFailure("security")

            def guard():
                if store.generation != generation:
                    raise CampaignFailure("index")

            fence = dispatch_guard.set(guard)
            deadline = provider_deadline.set(monotonic() + 1200)
            try:
                return store.build_index(self.embedding, expected_generation=generation)
            finally:
                dispatch_guard.reset(fence)
                provider_deadline.reset(deadline)

    @contextmanager
    def browser_query(self, principal, question, firmware, build, deadline, guard):
        # The one demonstration question is explicitly named in the frozen campaign manifest.
        case = Case.from_row(self.campaign.manifest["browser_demo"])
        if (principal, question, firmware) != (case.principal, case.question, case.firmware):
            raise CampaignFailure("forbidden")
        with self.transport.ledger.operation():
            self.transport.ledger.claim("browser")
            with self.campaign.scope(case, build, deadline, guard):
                try:
                    yield
                except CampaignFailure as exc:
                    if exc.reason == "security":
                        self.transport.ledger.stop()
                    raise


def model_configuration():
    return {
        "embedding_model": PROFILE.name,
        "embedding_dimension": PROFILE.dimension,
        "embedding_profile": PROFILE.version,
        "generation_model": GENERATION_MODEL,
        "generation_version": GENERATION_MODEL,
        "count_timeout_seconds": COUNT_TIMEOUT_SECONDS,
        "embedding_timeout_seconds": 5,
        "generation_timeout_seconds": 30,
        "hosted_http_seconds": HOSTED_QUERY_SECONDS,
        "top_k": TOP_K,
    }
