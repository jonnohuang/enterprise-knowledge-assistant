"""Owner-authenticated, free-form Gemini portfolio runtime."""

import json
import re
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import isfinite
from os import getenv
from pathlib import Path
from time import monotonic, time

from . import development_spend as spend
from .campaign import Case
from .controlled_inference import _NATIVE_SAFETY, DISCLOSURE
from .development import DevelopmentTransport, DevelopmentUsage, selection_schema
from .development_quota import PACIFIC
from .egress import CampaignFailure, _safe_text, dispatch_guard
from .gemini_http import _ENDPOINT, _request_payload
from .hosted import (
    GENERATION_MODEL,
    EmbeddingRequest,
    GeminiEmbedding,
    GeminiGeneration,
    GenerationRequest,
    provider_deadline,
)
from .ingest import digest
from .portfolio_hosted import INSTRUCTION, PRINCIPAL, PROFILE, PortfolioCatalog
from .safety import evidence_is_safe
from .sufficiency import normalized

CONSENT_HEADER = "x-eka-inference-consent"
MAX_QUESTION = 1000
ATTEMPTS_PER_QUESTION = 2
TOPICS = (
    (
        "wix-nameservers",
        "DNS hosting and registration with Wix name servers",
        r"\bnameserver\b|\bdomain registration\b|\bdomain.{0,32}\bregistrar\b|\b(?:my|current|existing) registrar\b",
    ),
    (
        "wix-pointing",
        "DNS records for Wix pointing",
        r"\b(?:pointing|cname|dns host|manage dns|dns provider|dns records?|dns zone|zone file|authoritative dns)\b",
    ),
    (
        "wix-propagation",
        "DNS propagation and certificate timing",
        r"\bdns.{0,45}\b(?:propagation|delay|availability)\b|\b(?:propagation|oldsite|old website)\b|\b(?:wix|certificate).{0,55}\b(?:certificate|https|ssl|issue|wait)\b",
    ),
    (
        "tech-atlas-index",
        "Find a document that failed Atlas indexing",
        r"\b(?:atlas|document|record|failure)\b.{0,55}\bindex\b|\bindex\b.{0,55}\b(?:failure|document|record|atlas|job)\b|\b(?:ctx_user_index_errors|err_textkey|documentlibrary)\b",
    ),
    (
        "tech-atlas-search",
        "Search for a literal hyphen in Atlas",
        r"\b(?:atlas|search|literal|identifier)\b.{0,55}\bhyphen\b|\bhyphen\b.{0,55}\b(?:atlas|search|term|identifier)\b",
    ),
    (
        "tech-mysql-monitor",
        "Missing IBM MySQL monitoring attributes",
        r"\bmysql\b.{0,55}\b(?:monitor\w*|agent|attributes?)\b|\b(?:monitor\w*|agent|attributes?)\b.{0,55}\bmysql\b",
    ),
    (
        "wix-dns-check",
        "Verify Wix A and CNAME lookups",
        r"\b(?:dns|cname|a record|pointing)\b.{0,55}\b(?:check|lookup|verify|location|resolvers?)\b|"
        r"\b(?:check|lookup|verify)\b.{0,55}\b(?:dns|cname|pointing)\b",
    ),
    (
        "tech-atlas-logging",
        "Find the Atlas Extensions logging settings",
        r"\batlas\b.{0,65}\b(?:log|log4j)\b|\blog4j\.properties\b",
    ),
)
_SEPARATE_REQUEST = re.compile(
    r"(?<=[?!])\s+|[\r\n]+|\band\s+(?=(?:also\s+)?(?:tell|write|explain|calculate|summari[sz]e|what is|where is)\b)"
)
SAFETY_SETTINGS = tuple(
    {"category": category, "threshold": "BLOCK_MEDIUM_AND_ABOVE"} for category in _NATIVE_SAFETY
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolio_r2_grant (
    reference TEXT PRIMARY KEY,
    binding TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0,1))
);
CREATE TABLE IF NOT EXISTS portfolio_r2_attempt (
    attempt_id INTEGER PRIMARY KEY REFERENCES development_attempt(id),
    reference TEXT NOT NULL REFERENCES portfolio_r2_grant(reference),
    subject TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class R2Allowance:
    reference: str
    packet_sha256: str
    subject: str
    expires_at: float
    per_user_attempts: int = 12
    daily_attempts: int = 24

    def __post_init__(self):
        if (
            not self.reference
            or not self.subject
            or not isfinite(self.expires_at)
            or not 1 <= self.per_user_attempts <= self.daily_attempts <= 24
        ):
            raise ValueError("Invalid portfolio R2 allowance")

    @property
    def binding(self):
        return digest(
            [
                self.reference,
                self.packet_sha256,
                self.subject,
                self.expires_at,
                self.per_user_attempts,
                self.daily_attempts,
                DISCLOSURE,
            ]
        )


# A separately approved activation commit must supply this binding. R1 never supplies it.
LIVE_ALLOWANCE: R2Allowance | None = None


def configured_grant():
    grant = LIVE_ALLOWANCE
    if grant is None or getenv("EKA_R2_SUBJECT") != grant.subject:
        raise ValueError("Free-form Gemini execution requires a separate named R2 allowance")
    return grant


@dataclass(frozen=True)
class QueryScope:
    question: str = field(repr=False)
    build: object
    store: object


class PortfolioR2Runtime:
    """Bind free-form dispatch to one named owner, a verified index and the shared ledger."""

    expanded = False
    disclosure = DISCLOSURE

    def __init__(
        self, transport: DevelopmentTransport, catalog: PortfolioCatalog, grant: R2Allowance
    ):
        if catalog.packet_sha256 != grant.packet_sha256 or catalog.expanded != self.expanded:
            raise ValueError("R2 requires the exact reviewed customer corpus")
        self.campaign = catalog
        self.grant = grant
        self.usage = transport.usage
        self._scope = ContextVar("portfolio_r2_scope", default=None)
        self.configure_scope(catalog)
        self.transport = transport
        if (
            transport.model != GENERATION_MODEL
            or transport.embedding_profile != PROFILE
            or transport.allow_document_embeddings
        ):
            raise ValueError("R2 requires the reviewed query-only provider configuration")
        transport.require_paid = True
        transport.authorized_end = grant.expires_at
        transport.record_attempt = self.record_attempt
        transport.validate_dispatch = self.validate_dispatch
        transport.safety_settings = SAFETY_SETTINGS
        self.embedding = GeminiEmbedding(transport, self, PROFILE)
        self.generation = GeminiGeneration(transport, self, INSTRUCTION, GENERATION_MODEL)

    def configure_scope(self, catalog):
        document_ids = {doc["document_id"] for doc in catalog.corpus}
        topics = [topic for topic in TOPICS if topic[0] in document_ids]
        self._topics = tuple(re.compile(pattern) for _, _, pattern in topics)
        self._guided_questions = {case.question for case in catalog.approvals}
        self.scenarios = tuple(
            {
                **scenario,
                "description": (
                    "A registrar maintains domain registration. A DNS host manages the DNS records."
                    if scenario["id"] == "customer-support"
                    else "Ask about the reviewed Atlas and MySQL support notes."
                ),
                "topics": [
                    label
                    for key, label, _ in topics
                    if key.startswith("wix-" if scenario["id"] == "customer-support" else "tech-")
                ],
            }
            for scenario in catalog.scenarios
        )

    @classmethod
    def approved_configuration(cls):
        return configured_grant(), PortfolioCatalog()

    @classmethod
    def from_env(cls):
        grant, catalog = cls.approved_configuration()
        spend.check_time(time(), authorized_end=grant.expires_at)
        runtime = cls(
            DevelopmentTransport.from_env(model=GENERATION_MODEL, embedding_profile=PROFILE),
            catalog,
            grant,
        )
        runtime.check_active()
        return runtime

    def register(self):
        """Initialize the approved grant in the existing ledger. Never un-revoke a grant."""
        with self.usage.exclusive(), closing(self.usage.connect()) as db:
            db.executescript(SCHEMA)
            with db:
                if (
                    spend.planned_reservation(
                        db,
                        GENERATION_MODEL,
                        "generateContent",
                        0,
                        time(),
                        authorized_end=self.grant.expires_at,
                    )
                    is None
                ):
                    raise CampaignFailure("spend_policy")
                db.execute(
                    "INSERT OR IGNORE INTO portfolio_r2_grant(reference,binding) VALUES (?,?)",
                    (self.grant.reference, self.grant.binding),
                )
                self._check_grant(db)

    def _check_grant(self, db):
        spend.check_time(time(), authorized_end=self.grant.expires_at)
        entry = db.execute(
            "SELECT binding, revoked FROM portfolio_r2_grant WHERE reference = ?",
            (self.grant.reference,),
        ).fetchone()
        if entry != (self.grant.binding, 0):
            raise CampaignFailure("forbidden")

    def check_active(self):
        with closing(self.usage.connect()) as db:
            self._check_grant(db)
            if not spend.active(db):
                raise CampaignFailure("spend_policy")

    def revoke(self):
        with closing(self.usage.connect()) as db, db:
            db.execute(
                "UPDATE portfolio_r2_grant SET revoked = 1 WHERE reference = ? AND binding = ?",
                (self.grant.reference, self.grant.binding),
            )

    def _remaining(self, db, day):
        count, per_user = db.execute(
            """SELECT count(*), count(CASE WHEN r.subject=? THEN 1 END)
               FROM portfolio_r2_attempt r JOIN development_attempt a ON a.id=r.attempt_id
               WHERE r.reference=? AND a.day=?""",
            (self.grant.subject, self.grant.reference, day),
        ).fetchone()
        return max(
            0, min(self.grant.daily_attempts - count, self.grant.per_user_attempts - per_user)
        )

    def usage_summary(self):
        now = datetime.fromtimestamp(time(), PACIFIC)
        reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        expiry = datetime.fromtimestamp(self.grant.expires_at, PACIFIC)
        with closing(self.usage.connect()) as db:
            self._check_grant(db)
            remaining = self._remaining(db, now.date().isoformat())
        return {
            "remaining": remaining,
            "typical_attempts": ATTEMPTS_PER_QUESTION,
            "reset_at": reset.isoformat() if reset < expiry else None,
            "expires_at": expiry.isoformat(),
        }

    def record_attempt(self, db, attempt, day):
        """Run within the transaction that adds the paid reservation."""
        self._check_grant(db)
        if not self._remaining(db, day):
            raise CampaignFailure("r2_quota")
        db.execute(
            "INSERT INTO portfolio_r2_attempt VALUES (?,?,?)",
            (attempt, self.grant.reference, self.grant.subject),
        )

    def in_scope(self, question):
        clauses = [
            item.strip() for item in _SEPARATE_REQUEST.split(normalized(question)) if item.strip()
        ]
        return question in self._guided_questions or (
            clauses
            and all(any(topic.search(clause) for topic in self._topics) for clause in clauses)
        )

    @contextmanager
    def browser_query(self, account, question, firmware, consent, build, store, deadline):
        if account != PRINCIPAL or consent != [self.disclosure] or firmware is not None:
            raise CampaignFailure("forbidden")
        if not _safe_text(question, MAX_QUESTION):
            raise CampaignFailure("unsafe_input")
        if not self.in_scope(question):
            raise CampaignFailure("outside_scope")

        def guard():
            self.check_active()
            if self.campaign.verify_index(store, self.embedding) != build:
                raise CampaignFailure("index")

        with self.transport.single_flight():
            guard()
            if self.usage_summary()["remaining"] < ATTEMPTS_PER_QUESTION:
                raise CampaignFailure("r2_quota")
            time_token = provider_deadline.set(
                min(
                    deadline,
                    monotonic() + spend.check_time(time(), authorized_end=self.grant.expires_at),
                )
            )
            guard_token = dispatch_guard.set(guard)
            token = self._scope.set(QueryScope(question, build, store))
            try:
                yield
                guard()
            finally:
                self._scope.reset(token)
                dispatch_guard.reset(guard_token)
                provider_deadline.reset(time_token)

    def check_documents(self, documents):
        raise CampaignFailure("forbidden")

    def check_question(self, texts):
        scope = self._scope.get()
        if (
            scope is None
            or texts != (scope.question,)
            or not _safe_text(scope.question, MAX_QUESTION)
        ):
            raise CampaignFailure("forbidden")

    def check_generation(self, request):
        self.check_question((request.question,))
        scope = self._scope.get()
        evidence = request.evidence
        if (
            request.firmware is not None
            or not 1 <= len(evidence) <= 5
            or len({item.evidence_id for item in evidence}) != len(evidence)
            or not all(_safe_text(item.excerpt, 1200) for item in evidence)
        ):
            raise CampaignFailure("forbidden")
        rows = scope.store.revalidate(
            PRINCIPAL, scope.build, tuple(item.evidence_id for item in evidence)
        )
        if any(
            not evidence_is_safe(row) or item.excerpt != row["excerpt"]
            for item, row in zip(evidence, rows, strict=True)
        ) or not self.reviewed_evidence(scope, evidence, rows):
            raise CampaignFailure("forbidden")

    def reviewed_evidence(self, scope, evidence, rows):
        case = Case("r2", "runtime", PRINCIPAL, scope.question, None)
        reviewed = self.campaign.allowed_context(case, scope.build)
        return all(
            reviewed.get(item) == row["document_id"]
            for item, row in zip(evidence, rows, strict=True)
        )

    def validate_dispatch(self, request, url, encoded):
        schema = None
        if isinstance(request, EmbeddingRequest) and request.task_type == "RETRIEVAL_QUERY":
            self.check_question(request.texts)
        elif isinstance(request, GenerationRequest) and request.instruction == INSTRUCTION:
            self.check_generation(request.data)
            schema = selection_schema(request.data)
        else:
            raise CampaignFailure("forbidden")
        method, expected = _request_payload(
            request,
            generation_model=GENERATION_MODEL,
            selection_schema=schema,
            embedding_profile=PROFILE,
            safety_settings=SAFETY_SETTINGS,
        )
        if url != f"{_ENDPOINT}/models/{request.model}:{method}" or encoded != json.dumps(
            expected, separators=(",", ":")
        ):
            raise CampaignFailure("security")


def main():
    import argparse
    import sqlite3

    parser = argparse.ArgumentParser(description="Manage the separately approved R2 grant locally.")
    parser.add_argument("action", choices=("register", "revoke"))
    args = parser.parse_args()
    try:
        grant = configured_grant()
        usage = DevelopmentUsage(
            Path.home() / ".local/share/eka/eka23-development", require_existing=True
        )
        transport = DevelopmentTransport(usage, None, GENERATION_MODEL, embedding_profile=PROFILE)
        runtime = PortfolioR2Runtime(transport, PortfolioCatalog(), grant)
        if args.action == "register":
            runtime.register()
        else:
            runtime.revoke()
    except (CampaignFailure, OSError, ValueError, sqlite3.Error) as exc:
        parser.error(getattr(exc, "reason", "R2 approval or shared ledger is unavailable"))


if __name__ == "__main__":
    main()
