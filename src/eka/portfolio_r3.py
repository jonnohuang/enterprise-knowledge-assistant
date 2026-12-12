"""Separately gated expanded portfolio and verified vector reuse."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from os import getenv, link
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, time

from . import development_spend as spend
from .campaign import CampaignEmbedding
from .development import DevelopmentTransport, DevelopmentUsage
from .egress import CampaignFailure, SyntheticEgressPolicy, dispatch_guard
from .gemini_http import _ENDPOINT, _request_payload
from .hosted import GENERATION_MODEL, EmbeddingRequest, provider_deadline
from .ingest import digest
from .portfolio_hosted import PROFILE, PortfolioCatalog
from .portfolio_r2 import SAFETY_SETTINGS, PortfolioR2Runtime, R2Allowance
from .retrieval import VectorStore

PRIVATE = Path.home() / ".local/share/eka/eka23-development"
DISCLOSURE = "EKA R3 expanded public-support-only Gemini disclosure v1"


@dataclass(frozen=True)
class R3Allowance(R2Allowance):
    allow_index_build: bool = False

    def __post_init__(self):
        super().__post_init__()
        if type(self.allow_index_build) is not bool or self.expires_at > spend.END:
            raise ValueError(
                "R3 requires explicit indexing permission and an active spending window"
            )

    @property
    def binding(self):
        return digest([super().binding, DISCLOSURE, self.allow_index_build])


# Bind the candidate and reviewed R3 digest only in a separately authorized activation.
R3_ALLOWANCE: R3Allowance | None = None


def reviewed_catalog():
    return PortfolioCatalog(expanded=True, safety_settings=SAFETY_SETTINGS)


class PortfolioR3Runtime(PortfolioR2Runtime):
    expanded = True
    disclosure = DISCLOSURE

    @classmethod
    def approved_configuration(cls):
        grant = R3_ALLOWANCE
        if type(grant) is not R3Allowance or getenv("EKA_R3_SUBJECT") != grant.subject:
            raise ValueError("Expanded Gemini execution requires a separate named R3 allowance")
        return grant, reviewed_catalog()

    def build_index(self, source: Path, destination: Path, transport_factory):
        """Copy the verified six-source SQLite index, then embed only the approved additions."""
        if not isinstance(self.grant, R3Allowance) or self.grant.allow_index_build is not True:
            raise CampaignFailure("forbidden")
        self.check_active()
        legacy = PortfolioCatalog()
        added = self.campaign.documents - legacy.documents
        if not legacy.documents < self.campaign.documents or len(added) != 2:
            raise CampaignFailure("forbidden")
        if destination.exists() or destination.is_symlink():
            raise ValueError("Choose a fresh R3 index path")

        def exact_document(request, url, encoded):
            if (
                not isinstance(request, EmbeddingRequest)
                or request.task_type != "RETRIEVAL_DOCUMENT"
                or not any(request.texts == (item.text,) for item in added)
            ):
                raise CampaignFailure("forbidden")
            method, payload = _request_payload(request, embedding_profile=PROFILE)
            if url != f"{_ENDPOINT}/models/{PROFILE.name}:{method}" or encoded != json.dumps(
                payload, separators=(",", ":")
            ):
                raise CampaignFailure("security")

        transport = transport_factory(
            model=GENERATION_MODEL,
            embedding_profile=PROFILE,
            allow_document_embeddings=True,
            require_paid=True,
            authorized_end=self.grant.expires_at,
            record_attempt=self.record_attempt,
            validate_dispatch=exact_document,
        )
        provider = CampaignEmbedding(transport, SyntheticEgressPolicy(documents=added), PROFILE)
        with TemporaryDirectory(prefix=".eka-r3-index-", dir=destination.parent) as work:
            staging = Path(work) / "index.db"
            with (
                closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src,
                closing(sqlite3.connect(staging)) as dst,
            ):
                src.backup(dst)
            with self.campaign.source_snapshot() as root, VectorStore(staging) as store:
                legacy.verify_index(store, provider)
                generation = store.publish(root, expected_generation=store.generation)

                def guard():
                    self.check_active()
                    if (
                        store.generation != generation
                        or store.index_document_inputs() != self.campaign.documents
                    ):
                        raise CampaignFailure("index")

                with transport.single_flight():
                    guard()
                    if self.usage_summary()["remaining"] < len(added):
                        raise CampaignFailure("r2_quota")
                    deadline = provider_deadline.set(
                        monotonic()
                        + min(60, spend.check_time(time(), authorized_end=self.grant.expires_at))
                    )
                    fence = dispatch_guard.set(guard)
                    try:
                        store.build_index(provider, expected_generation=generation)
                        self.campaign.verify_index(store, provider)
                        guard()
                    finally:
                        dispatch_guard.reset(fence)
                        provider_deadline.reset(deadline)
            with closing(sqlite3.connect(staging)) as db:
                db.execute("PRAGMA journal_mode=DELETE")
            staging.chmod(0o600)
            link(staging, destination)


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("review", "register", "build-index", "revoke"))
    args = parser.parse_args()
    try:
        if args.action == "review":
            catalog = reviewed_catalog()
            print(f"R3 proposal packet SHA-256 {catalog.packet_sha256}")
            configured = "present" if R3_ALLOWANCE is not None else "absent"
            print(f"{len(catalog.documents)} public passages. Compiled R3 allowance: {configured}.")
            return
        grant, catalog = PortfolioR3Runtime.approved_configuration()
        usage = DevelopmentUsage(PRIVATE, require_existing=True)
        runtime = PortfolioR3Runtime(
            DevelopmentTransport(usage, None, GENERATION_MODEL, embedding_profile=PROFILE),
            catalog,
            grant,
        )
        if args.action == "register":
            runtime.register()
        elif args.action == "revoke":
            runtime.revoke()
        else:
            runtime.build_index(
                PRIVATE / "portfolio-customer-v1.db",
                PRIVATE / "portfolio-customer-r3.db",
                DevelopmentTransport.from_env,
            )
    except (CampaignFailure, OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        parser.error(getattr(exc, "reason", "R3 approval, corpus or shared ledger is unavailable"))


if __name__ == "__main__":
    main()
