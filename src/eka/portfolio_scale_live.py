"""Private Gemini runtime for an exactly approved reviewed release."""

import json
import os
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from os import getenv, link
from pathlib import Path
from stat import S_IMODE, S_ISREG
from tempfile import TemporaryDirectory
from time import monotonic, time

from . import development_spend as spend
from .campaign import CampaignEmbedding
from .development import DevelopmentTransport, DevelopmentUsage, selection_schema
from .development_quota import PACIFIC, token_reserve
from .egress import CampaignFailure, SyntheticEgressPolicy, _safe_text, dispatch_guard
from .embeddings import EmbeddingError, normalize
from .gemini_http import _ENDPOINT, _request_payload
from .generation import GenerationInput, SourceExcerpt
from .hosted import (
    GENERATION_MODEL,
    MAX_OUTPUT_TOKENS,
    EmbeddingRequest,
    GenerationRequest,
    provider_deadline,
)
from .ingest import canonical_json, digest, directory
from .portfolio_hosted import INSTRUCTION, PROFILE, PortfolioCatalog
from .portfolio_r2 import (
    ATTEMPTS_PER_QUESTION,
    MAX_QUESTION,
    SAFETY_SETTINGS,
    SCHEMA,
    PortfolioR2Runtime,
)
from .portfolio_scale import (
    ScaleRelease,
    _read_review,
    _reviewed_text,
    _validate_record,
    build_release,
)
from .retrieval import RetrievalStrategy, VectorStore
from .source_inventory import MQ, TECH, WIX

DISCLOSURE = "eka-reviewed-support-gemini-v1"
MAX_EMBEDDING_INPUT = 2048
MAX_CONTEXT = 5
_RELEASE_SOURCES = Path(__file__).resolve().parents[2] / "data/portfolio-scale"
_HOSTED_DATASETS = frozenset({WIX, TECH, MQ})
_PHASES = ("indexing", "engineering", "owner")
_ATTEMPTS = """
CREATE TABLE IF NOT EXISTS portfolio_scale_attempt (
    attempt_id INTEGER PRIMARY KEY REFERENCES development_attempt(id),
    reference TEXT NOT NULL REFERENCES portfolio_r2_grant(reference),
    phase TEXT NOT NULL CHECK (phase IN ('indexing','engineering','owner'))
);
"""


class LiveCatalog(ScaleRelease):
    expanded = True
    compact_comparison_context = True

    def __init__(self, root):
        super().__init__(root)
        if (
            not self.outbound_inputs
            or self.outbound_inputs != self.inputs
            or any(row["dataset"] not in _HOSTED_DATASETS for row in self.records)
            or any(not _safe_text(item.text, 1200) for item in self.outbound_inputs)
            or len(self.scenarios) != 2
        ):
            raise ValueError("Live indexing requires a wholly approved two-scenario release")
        plan = self.embedding_plan()
        if plan["maximum_document_input_reservation"] > MAX_EMBEDDING_INPUT:
            raise ValueError("A document exceeds the confirmed Gemini embedding input ceiling")
        sample = "review example"
        example = GenerationInput(sample, None, (SourceExcerpt("0" * 64, sample),))
        self.packet_sha256 = digest(
            [
                plan["release_sha256"],
                plan["candidate_outbound_sha256"],
                _ENDPOINT,
                INSTRUCTION,
                MAX_QUESTION,
                MAX_OUTPUT_TOKENS,
                DISCLOSURE,
                MAX_CONTEXT,
                MAX_EMBEDDING_INPUT,
                _request_payload(
                    GenerationRequest(GENERATION_MODEL, INSTRUCTION, example, MAX_OUTPUT_TOKENS),
                    generation_model=GENERATION_MODEL,
                    selection_schema=selection_schema(example),
                    safety_settings=SAFETY_SETTINGS,
                ),
                [
                    _request_payload(
                        EmbeddingRequest(PROFILE.name, task, PROFILE.dimension, (sample,)),
                        embedding_profile=PROFILE,
                    )
                    for task in ("RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY")
                ],
            ]
        )
        passages = defaultdict(set)
        for item in self.outbound_inputs:
            passages[self.chunk_documents[item.chunk_id]].add(item.text)
        self.passages = dict(passages)


def prepare_hosted_release(output):
    """Build the exact permitted corpus locally before requesting any dispatch."""
    records, examples = {}, []
    with TemporaryDirectory(prefix="eka-hosted-review-") as workspace:
        root = Path(workspace)
        for subdir in ("expanded", "hosted"):
            source = _RELEASE_SOURCES / subdir
            review = _read_review(source / "review.json")
            examples.extend(review["examples"])
            with directory(source.resolve().parts[1:]) as descriptor:
                for row in review["records"]:
                    _validate_record(row)
                    if row["provider_review"] is None:
                        continue
                    identity = row["document_id"]
                    if row["dataset"] not in _HOSTED_DATASETS or identity in records:
                        raise ValueError("Invalid hosted source selection")
                    path = f"{identity}.md"
                    (root / path).write_text(_reviewed_text(descriptor, row), encoding="utf-8")
                    records[identity] = {**row, "path": path}
        review = {
            "version": 1,
            "review": "Permitted hosted subset of the WixQA and EKA factual corpus plus IBM MQ operational notes.",
            "records": list(records.values()),
            "examples": [item for item in examples if records.keys() >= set(item["requires"])],
        }
        manifest = root / "review.json"
        manifest.write_text(canonical_json(review) + "\n", encoding="utf-8")
        build_release(manifest, root, output)
    return LiveCatalog(output)


class ResumableEmbeddings(CampaignEmbedding):
    """Retain successful vectors after an interrupted private index build."""

    def __init__(self, transport, documents, cache):
        super().__init__(transport, SyntheticEgressPolicy(documents=documents), PROFILE)
        self.cache = cache

    def embed_documents(self, documents):
        self.policy.check_documents(documents)
        result = []
        for item in documents:
            key = digest([PROFILE.version, item.chunk_id, item.visibility, item.text])
            row = self.cache.execute("SELECT vector FROM completed WHERE key=?", (key,)).fetchone()
            if row is not None:
                try:
                    result.append(normalize(json.loads(row[0]), PROFILE.dimension))
                except ValueError, TypeError, EmbeddingError:
                    raise CampaignFailure("index") from None
                continue
            vector = self._embed("RETRIEVAL_DOCUMENT", (item.text,))[0]
            with self.cache:
                self.cache.execute("INSERT INTO completed VALUES (?,?)", (key, json.dumps(vector)))
            result.append(vector)
        return result


def _open_cache(path):
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(descriptor)
        if (
            not S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or S_IMODE(info.st_mode) != 0o600
        ):
            raise ValueError("A private owner-only embedding cache is required")
    finally:
        os.close(descriptor)
    return sqlite3.connect(path)


@dataclass(frozen=True)
class ScaleAllowance:
    subject: str
    candidate_sha: str
    packet_sha256: str
    budget: spend.CampaignBudget
    indexing_attempts: int
    engineering_attempts: int
    owner_attempts: int
    owner_floor: int

    def __post_init__(self):
        if (
            not self.subject
            or not re.fullmatch(r"[a-f0-9]{40}", self.candidate_sha)
            or not re.fullmatch(r"[a-f0-9]{64}", self.packet_sha256)
            or any(
                type(n) is not int or n < 1
                for n in (
                    self.indexing_attempts,
                    self.engineering_attempts,
                    self.owner_attempts,
                    self.owner_floor,
                )
            )
            or self.owner_floor >= self.budget.cap
        ):
            raise ValueError("Invalid corpus campaign allowance")

    @property
    def reference(self):
        return self.budget.reference

    @property
    def expires_at(self):
        return self.budget.expires_at

    @property
    def binding(self):
        return digest(
            [
                self.subject,
                self.candidate_sha,
                self.packet_sha256,
                self.budget.binding,
                self.indexing_attempts,
                self.engineering_attempts,
                self.owner_attempts,
                self.owner_floor,
                DISCLOSURE,
            ]
        )


# An authorized activation names the exact commit, scope and packet. No shipped grant.
SCALE_ALLOWANCE: ScaleAllowance | None = None


def configured_grant():
    grant = SCALE_ALLOWANCE
    if type(grant) is not ScaleAllowance or getenv("EKA_SCALE_SUBJECT") != grant.subject:
        raise ValueError("A separate exact corpus campaign is required")
    return grant


class PortfolioScaleRuntime(PortfolioR2Runtime):
    expanded = True
    disclosure = DISCLOSURE
    retrieval_strategy = RetrievalStrategy.RRF

    def __init__(self, transport, catalog, grant, phase):
        if type(grant) is not ScaleAllowance or phase not in _PHASES:
            raise ValueError("A reviewed campaign and explicit phase are required")
        self.phase = phase
        super().__init__(transport, catalog, grant)
        transport.budget = grant.budget

    def configure_scope(self, catalog):
        self.scenarios = catalog.scenarios

    def in_scope(self, question):
        return self.phase != "indexing" and self.campaign.outbound_scope.in_scope(question)

    def reviewed_evidence(self, scope, evidence, rows):
        return all(
            item.excerpt in self.campaign.passages.get(row["document_id"], ())
            for item, row in zip(evidence, rows, strict=True)
        )

    def validate_dispatch(self, request, url, encoded):
        if isinstance(request, EmbeddingRequest) and token_reserve(encoded) > MAX_EMBEDDING_INPUT:
            raise CampaignFailure("outside_scope")
        super().validate_dispatch(request, url, encoded)

    @classmethod
    def from_env(cls):
        runtime = cls._configured(getenv("EKA_SCALE_PHASE"))
        if runtime.phase == "indexing":
            raise ValueError("Index permission does not authorize browser access")
        runtime.check_active()
        return runtime

    @classmethod
    def _configured(cls, phase):
        grant = configured_grant()
        root = getenv("EKA_SCALE_RELEASE")
        if not root:
            raise ValueError("An approved release directory is required")
        spend.check_time(time(), budget=grant.budget)
        catalog = LiveCatalog(Path(root))
        if catalog.packet_sha256 != grant.packet_sha256:
            raise ValueError("Reviewed corpus packet does not match the grant")
        transport = DevelopmentTransport.from_env(model=GENERATION_MODEL, embedding_profile=PROFILE)
        return cls(transport, catalog, grant, phase)

    def register(self):
        with self.usage.exclusive(), closing(self.usage.connect()) as db:
            db.executescript(SCHEMA + _ATTEMPTS)
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "INSERT OR IGNORE INTO development_spend_approval VALUES (?,?)",
                    (self.grant.reference, self.grant.budget.binding),
                )
                db.execute(
                    "INSERT OR IGNORE INTO portfolio_r2_grant(reference,binding) VALUES (?,?)",
                    (self.grant.reference, self.grant.binding),
                )
                self._check_grant(db)
                if (
                    spend.planned_reservation(
                        db, GENERATION_MODEL, "generateContent", 0, time(), budget=self.grant.budget
                    )
                    is None
                ):
                    raise CampaignFailure("spend_policy")

    def _check_grant(self, db):
        if (
            db.execute(
                "SELECT 1 FROM sqlite_schema WHERE name='portfolio_scale_attempt' AND type='table'"
            ).fetchone()
            is None
        ):
            raise CampaignFailure("forbidden")
        super()._check_grant(db)
        spend.check_time(time(), budget=self.grant.budget)
        self.grant.budget.confirm(db)

    def _remaining(self, db, _day=None):
        used = db.execute(
            "SELECT count(*) FROM portfolio_scale_attempt WHERE reference=? AND phase=?",
            (self.grant.reference, self.phase),
        ).fetchone()[0]
        return max(0, getattr(self.grant, f"{self.phase}_attempts") - used)

    def usage_summary(self):
        with closing(self.usage.connect()) as db:
            self._check_grant(db)
            remaining = self._remaining(db)
        return {
            "remaining": remaining,
            "typical_attempts": ATTEMPTS_PER_QUESTION,
            "reset_at": None,
            "expires_at": datetime.fromtimestamp(self.grant.expires_at, PACIFIC).isoformat(),
        }

    def record_attempt(self, db, attempt, _day):
        self._check_grant(db)
        if not self._remaining(db):
            raise CampaignFailure("r2_quota")
        accounted = db.execute(
            "SELECT coalesce(sum(accounted),0) FROM development_spend"
        ).fetchone()[0]
        if self.phase != "owner" and self.grant.budget.cap - accounted < self.grant.owner_floor:
            raise CampaignFailure("spend_limit")
        db.execute(
            "INSERT INTO portfolio_scale_attempt VALUES (?,?,?)",
            (attempt, self.grant.reference, self.phase),
        )

    def build_index(self, destination, *, reuse=None):
        if self.phase != "indexing" or self.transport.wire is None:
            raise CampaignFailure("forbidden")
        self.check_active()
        texts = {item.text for item in self.campaign.outbound_inputs}

        def validate_document(request, url, encoded):
            if (
                not isinstance(request, EmbeddingRequest)
                or request.task_type != "RETRIEVAL_DOCUMENT"
                or len(request.texts) != 1
                or request.texts[0] not in texts
                or token_reserve(encoded) > MAX_EMBEDDING_INPUT
            ):
                raise CampaignFailure("forbidden")
            method, payload = _request_payload(request, embedding_profile=PROFILE)
            if url != f"{_ENDPOINT}/models/{PROFILE.name}:{method}" or encoded != json.dumps(
                payload, separators=(",", ":")
            ):
                raise CampaignFailure("security")

        transport = DevelopmentTransport(
            self.usage,
            self.transport.wire,
            GENERATION_MODEL,
            embedding_profile=PROFILE,
            require_paid=True,
            allow_document_embeddings=True,
            budget=self.grant.budget,
            authorized_end=self.grant.expires_at,
            validate_dispatch=validate_document,
            record_attempt=self.record_attempt,
        )
        if destination.exists() or destination.is_symlink():
            raise ValueError("Choose a fresh live index path")
        with TemporaryDirectory(prefix=".eka-scale-live-", dir=destination.parent) as workspace:
            staging = Path(workspace) / "index.db"
            with VectorStore(staging) as store:
                generation = store.publish(self.campaign.root, expected_generation=0)
                if store.index_document_inputs() != self.campaign.outbound_inputs:
                    raise CampaignFailure("index")

                def guard():
                    self.check_active()
                    if store.generation != generation:
                        raise CampaignFailure("index")

                with (
                    transport.single_flight(),
                    closing(
                        _open_cache(
                            destination.parent
                            / f".scale-embeddings-{self.campaign.packet_sha256}.sqlite3"
                        )
                    ) as cache,
                ):
                    guard()
                    cache.execute(
                        "CREATE TABLE IF NOT EXISTS completed(key TEXT PRIMARY KEY, vector TEXT NOT NULL)"
                    )
                    provider = ResumableEmbeddings(transport, self.campaign.outbound_inputs, cache)
                    deadline = provider_deadline.set(
                        monotonic() + min(1200, spend.check_time(time(), budget=self.grant.budget))
                    )
                    fence = dispatch_guard.set(guard)
                    try:
                        if reuse is None:
                            store.build_index(provider, expected_generation=generation)
                        else:
                            previous_root = reuse.resolve().parent
                            prior = (
                                LiveCatalog(previous_root)
                                if (previous_root / "review.json").is_file()
                                else PortfolioCatalog()
                            )
                            with VectorStore(reuse, read_only=True) as previous:
                                prior.verify_index(previous, provider)
                                store.build_index(
                                    provider, expected_generation=generation, reuse_from=previous
                                )
                        self.campaign.verify_index(store, provider)
                        guard()
                    finally:
                        dispatch_guard.reset(fence)
                        provider_deadline.reset(deadline)
            staging.chmod(0o600)
            link(staging, destination)


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=("prepare", "review", "register", "build-index", "revoke")
    )
    parser.add_argument("path", type=Path, nargs="?")
    parser.add_argument("--reuse", type=Path)
    args = parser.parse_args()
    if (args.path is not None) != (args.command in {"prepare", "review", "build-index"}):
        parser.error(
            "Supply a fresh directory for prepare, a release for review, or a database path for build-index"
        )
    if args.reuse is not None and args.command != "build-index":
        parser.error("Use --reuse only with build-index")
    try:
        if args.command in {"prepare", "review"}:
            catalog = (
                prepare_hosted_release(args.path)
                if args.command == "prepare"
                else LiveCatalog(args.path)
            )
            plan = catalog.embedding_plan()
            embedding_rate, _, output_rate = spend.CAMPAIGN_RATE_FLOORS
            plan.update(
                packet_sha256=catalog.packet_sha256,
                proposed_cumulative_cap_usd=spend.SCALE_CAP_NANO_USD / 1_000_000_000,
                proposed_embedding_reserve_usd=plan["input_token_reservation"]
                * embedding_rate
                / 1_000_000_000,
                proposed_output_hold_usd=(spend.MAX_MODEL_OUTPUT + MAX_OUTPUT_TOKENS)
                * output_rate
                / 1_000_000_000,
            )
            print(json.dumps(plan, sort_keys=True))
        elif args.command == "revoke":
            grant = configured_grant()
            usage = DevelopmentUsage(
                Path.home() / ".local/share/eka/eka23-development", require_existing=True
            )
            with closing(usage.connect()) as db, db:
                updated = db.execute(
                    "UPDATE portfolio_r2_grant SET revoked=1 WHERE reference=? AND binding=?",
                    (grant.reference, grant.binding),
                ).rowcount
                if updated != 1:
                    raise CampaignFailure("forbidden")
        else:
            runtime = PortfolioScaleRuntime._configured("indexing")
            if args.command == "register":
                runtime.register()
            else:
                runtime.build_index(args.path, reuse=args.reuse)
    except (CampaignFailure, ValueError, OSError) as exc:
        parser.error(
            getattr(exc, "reason", "Corpus, approval, credential route or index is unavailable")
        )


if __name__ == "__main__":
    main()
