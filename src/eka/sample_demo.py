"""Build and serve the repository's synthetic Gemini sample with a user's API key."""

import json
import os
import re
from contextvars import ContextVar
from time import monotonic

from .campaign import Campaign, Case
from .corpus import _prepare
from .development import DevelopmentRuntime, DevelopmentTransport, DevelopmentUsage
from .egress import CampaignFailure, SyntheticEgressPolicy, dispatch_guard
from .embeddings import DocumentEmbeddingInput, EmbeddingProfile
from .evaluate_smoke import FIXTURES, load_fixtures
from .gemini_http import SANDBOX_PLACEHOLDER_PREFIX, _request, check_curl
from .hosted import EMBEDDING_PROFILE, GENERATION_MODEL, provider_deadline
from .ingest import canonical_json, open_manifest
from .retrieval import IndexUnavailable, VectorStore

GENERATION_MODELS = (GENERATION_MODEL, "gemini-3.5-flash-lite")
EMBEDDING_MODELS = (EMBEDDING_PROFILE.name, "gemini-embedding-2")


class SampleCatalog(Campaign):
    """Use the published training timer fixture and two exact browser questions."""

    def __init__(self):
        case = json.loads(load_fixtures()["case.json"])
        self.root = FIXTURES
        self.cases = {
            "development": [
                {
                    "id": "timer-start",
                    "split": "development",
                    "principal": case["principal"],
                    "question": case["question"],
                    "firmware": None,
                },
                {
                    "id": "timer-abstain",
                    "split": "development",
                    "principal": case["principal"],
                    "question": "How long does the Juniper training timer battery last?",
                    "firmware": None,
                },
            ]
        }
        with open_manifest(self.root / "corpus") as (root_fd, _, entries):
            self.corpus = [{**entry, "chunks": _prepare(root_fd, entry)[3]} for entry in entries]
        self.documents = frozenset(
            {
                DocumentEmbeddingInput(
                    case["chunk_id"], canonical_json(case["visibility"]), case["excerpt"]
                )
            }
        )
        self.approvals = {Case.from_row(row) for row in self.cases["development"]}
        self._document_policy = SyntheticEgressPolicy(documents=self.documents)
        self._approved = ContextVar("approved_sample_case", default=None)


def sample_profile():
    model = os.getenv("EKA_EMBEDDING_MODEL", EMBEDDING_PROFILE.name)
    dimension = int(os.getenv("EKA_EMBEDDING_DIMENSIONS", "768"))
    if model not in EMBEDDING_MODELS or dimension not in (768, 1536, 3072):
        raise ValueError(
            "Use gemini-embedding-001 or gemini-embedding-2 at 768, 1536 or 3072 dimensions"
        )
    return EmbeddingProfile(model, dimension, "gemini-public-sample-r1")


class SampleRuntime(DevelopmentRuntime):
    @classmethod
    def from_env(cls):
        credential = os.getenv("GEMINI_API_KEY", "")
        if credential.startswith(SANDBOX_PLACEHOLDER_PREFIX) or not re.fullmatch(
            r"(?:[A-Za-z0-9_-]{20,128}|AQ\.[A-Za-z0-9_-]{20,125})", credential
        ):
            raise ValueError("Set your Gemini API key as GEMINI_API_KEY for --hosted")
        model = os.getenv("EKA_GENERATION_MODEL", GENERATION_MODEL)
        if model not in GENERATION_MODELS:
            raise ValueError(
                "Hosted sample generation supports gemini-3.1-flash-lite and gemini-3.5-flash-lite"
            )
        profile = sample_profile()
        directory = os.getenv("EKA_DEVELOPMENT_STATE")
        if not directory:
            raise ValueError("EKA_DEVELOPMENT_STATE is required")
        check_curl()
        usage = DevelopmentUsage(
            directory, sample_daily_limit=int(os.getenv("EKA_DAILY_ATTEMPTS", "60"))
        )

        def wire(url, data, deadline):
            return _request(url, credential, data, deadline)

        transport = DevelopmentTransport(
            usage, wire, model, embedding_profile=profile, allow_document_embeddings=True
        )
        return cls(transport, SampleCatalog())

    def prepare(self, database):
        with VectorStore(database) as store:
            try:
                return self.campaign.verify_index(store, self.embedding)
            except IndexUnavailable:
                pass
            generation = store.generation
            if not generation:
                generation = store.publish(self.campaign.root / "corpus", expected_generation=0)

            def guard():
                if (
                    store.generation != generation
                    or store.index_document_inputs() != self.campaign.documents
                ):
                    raise CampaignFailure("forbidden")

            guard()
            fence = dispatch_guard.set(guard)
            deadline = provider_deadline.set(monotonic() + 30)
            try:
                store.build_index(self.embedding, expected_generation=generation)
                return self.campaign.verify_index(store, self.embedding)
            finally:
                provider_deadline.reset(deadline)
                dispatch_guard.reset(fence)
