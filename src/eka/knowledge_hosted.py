"""Guarded Gemini execution and exact local staging for corrective knowledge."""

import argparse
import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import datetime
from hashlib import sha256
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, time

from . import development_spend as spend
from .development import DevelopmentTransport, DevelopmentUsage
from .development_quota import CONFIG_FILE, PACIFIC, ProjectQuotas, token_reserve
from .egress import CampaignFailure, _safe_text, dispatch_guard
from .embeddings import normalize
from .gemini_http import (
    _ENDPOINT,
    _request,
    _request_payload,
    _sandbox_proxy,
    check_curl,
    generation_candidate,
)
from .hosted import EmbeddingRequest, GeminiEmbedding, _call, provider_deadline
from .ingest import digest, unique_keys
from .knowledge import (
    COMPLEX,
    EMPLOYEE,
    ROUTINE,
    SYNTHESIS_OUTPUT_LIMIT,
    WIX,
    Routing,
    SynthesisInput,
    _hosted_plan,
    applicable_passage,
    index_input_digest,
    synthesis_passage,
)
from .knowledge_grounding import ANSWER_INSTRUCTION, ANSWER_SCHEMA
from .portfolio_hosted import PRINCIPAL, PROFILE
from .portfolio_r2 import SAFETY_SETTINGS
from .portfolio_scale_live import ResumableEmbeddings, _open_cache
from .retrieval import IndexUnavailable, VectorStore, indexed_evidence_id
from .safety import evidence_is_safe

DISCLOSURE = "eka-corrective-public-knowledge-gemini-v1"
MAX_QUESTION = 1000
MAX_EMBEDDING_INPUT = 2048
PHASES = ("indexing", "engineering", "owner")


@dataclass(frozen=True)
class GenerationApproval:
    model: str
    version: str
    input_rate: int
    output_rate: int
    billed_output: int | None = None
    bound_record: str | None = None

    def __post_init__(self):
        if (
            self.model not in (ROUTINE, COMPLEX)
            or not re.fullmatch(re.escape(self.model) + r"(?:-[a-z0-9.:-]{1,48})?", self.version)
            or type(self.input_rate) is not int
            or type(self.output_rate) is not int
            or not 0 < self.input_rate <= spend.INPUT_RATE
            or not 0 < self.output_rate <= spend.OUTPUT_RATE
            or (
                self.billed_output is not None
                and not (
                    self.bound_record
                    and SYNTHESIS_OUTPUT_LIMIT <= self.billed_output <= spend.MAX_MODEL_OUTPUT
                )
            )
        ):
            raise ValueError("Invalid corrective generation approval")


@dataclass(frozen=True)
class CorrectiveGrant:
    reference: str
    candidate_sha: str
    tier: str
    phase: str
    project_record: str
    credential_binding: str
    quota_sha256: str
    tariff_record: str
    starts_at: float
    expires_at: float
    # Each scope binds the exact index input digest and a tier-specific processing decision.
    scopes: tuple[tuple[str, str, str], ...]
    routing: Routing
    models: tuple[GenerationApproval, ...]
    attempts: tuple[int, int, int]
    cap: int
    owner_floor: int
    embedding_input_rate: int
    flash_compatibility: str | None = None

    def __post_init__(self):
        names = {name for name, _, _ in self.scopes}
        model_ids = {item.model for item in self.models}
        if (
            not self.reference
            or self.reference == "EAEP-2026-12-12-EKA4-SCALE-R1"
            or not re.fullmatch(r"[a-f0-9]{40}", self.candidate_sha)
            or self.tier not in {"free", "paid"}
            or self.phase not in PHASES
            or not self.project_record
            or not self.tariff_record
            or any(
                not re.fullmatch(r"[a-f0-9]{64}", item)
                for item in (self.credential_binding, self.quota_sha256)
            )
            or not all(isfinite(n) for n in (self.starts_at, self.expires_at))
            or not spend.START <= self.starts_at < self.expires_at
            or not names
            or len(names) != len(self.scopes)
            or names - {EMPLOYEE, WIX}
            or any(
                not re.fullmatch(r"[a-f0-9]{64}", stamp) or not rights
                for _, stamp, rights in self.scopes
            )
            or model_ids != {self.routing.routine_model, self.routing.complex_model}
            or len(model_ids) != len(self.models)
            or (COMPLEX in model_ids and not self.flash_compatibility)
            or len(self.attempts) != len(PHASES)
            or any(type(n) is not int or n < 0 for n in self.attempts)
            or type(self.embedding_input_rate) is not int
            or not 0 < self.embedding_input_rate <= spend.INPUT_RATE
            or (self.tier == "free" and (self.cap != 0 or self.owner_floor != 0))
            or (
                self.tier == "paid"
                and not 0 <= self.owner_floor < self.cap <= spend.SCALE_CAP_NANO_USD
            )
            or (self.tier == "paid" and self.attempts[2] and not self.owner_floor)
        ):
            raise ValueError("Invalid corrective hosted grant")

    @property
    def binding(self):
        return digest(
            [
                asdict(self),
                DISCLOSURE,
                asdict(PROFILE),
                SYNTHESIS_OUTPUT_LIMIT,
                ANSWER_INSTRUCTION,
                ANSWER_SCHEMA,
                SAFETY_SETTINGS,
            ]
        )

    def confirm(self, db):
        if db.execute(
            "SELECT binding FROM development_spend_approval WHERE reference=?", (self.reference,)
        ).fetchone() != (self.binding,):
            raise CampaignFailure("spend_policy")

    def generation(self, model):
        for item in self.models:
            if item.model == model:
                return item
        raise CampaignFailure("forbidden")

    def rates(self, model, method):
        if model == PROFILE.name and method == "embedContent":
            return self.embedding_input_rate, 0
        if method == "generateContent":
            item = self.generation(model)
            return item.input_rate, item.output_rate
        raise CampaignFailure("spend_policy")

    def output_reservation(self, model, advertised_limit):
        output = self.generation(model).billed_output
        return advertised_limit + SYNTHESIS_OUTPUT_LIMIT if output is None else output


# A reviewed activation decision must supply a new binding and persist its approval.
ALLOWANCE: CorrectiveGrant | None = None


class CorrectiveTransport(DevelopmentTransport):
    attempts = 1

    def encode(self, request):
        if isinstance(request, SynthesisInput):
            return "generateContent", request.gemini_payload()
        return super().encode(request)

    @staticmethod
    def request_timeout(request):
        return 25 if isinstance(request, EmbeddingRequest) else 34

    def decode_generation(self, body, request, version, diagnostics):
        if not isinstance(request, SynthesisInput):
            raise ValueError
        expected = self.approval.generation(request.model)
        if version != expected.version:
            diagnostics["check"] = "model_version"
            raise ValueError
        (candidate,) = body["candidates"]
        finish = candidate["finishReason"]
        diagnostics["check"] = "finish_reason"
        if finish == "STOP":
            text = generation_candidate(body, expected.version, diagnostics)
            result = json.loads(text, object_pairs_hook=unique_keys)
        elif finish in ("MAX_TOKENS", "SAFETY", "RECITATION", "OTHER"):
            result = {"outcome": "insufficient", "message": "", "claims": []}
        else:
            raise ValueError
        diagnostics["finish"] = finish
        usage = body.get("usageMetadata")
        if usage is None and finish != "STOP":
            return result, (None, None)
        prompt = usage["promptTokenCount"]
        output = usage["candidatesTokenCount"]
        thinking = usage.get("thoughtsTokenCount", 0)
        if (
            any(type(n) is not int for n in (prompt, output, thinking, usage["totalTokenCount"]))
            or not 0 < prompt <= self.approval.routing.complex_tokens
            or not (1 if finish == "STOP" else 0) <= output <= SYNTHESIS_OUTPUT_LIMIT
            or thinking < 0
            or output + thinking + prompt != usage["totalTokenCount"]
        ):
            raise ValueError
        diagnostics.update(
            input_tokens=prompt,
            output_tokens=output,
            thinking_tokens=usage.get("thoughtsTokenCount"),
        )
        diagnostics["check"] = "passed"
        return result, (prompt, output + thinking)

    def observe(self, attempt, request, outcome, diagnostics, version):
        trace = self.trace.get()
        if trace is not None:
            trace.append(
                (
                    attempt,
                    request.model,
                    isinstance(request, EmbeddingRequest),
                    outcome,
                    diagnostics,
                    version,
                )
            )


@dataclass(frozen=True)
class QueryAuthorization:
    profile: object
    question: str = field(repr=False)
    build: object
    store: VectorStore
    intent: str
    applicability: str
    reviewed_ids: frozenset[str] = field(default=frozenset(), repr=False)


class CorrectiveRuntime:
    disclosure = DISCLOSURE

    def __init__(self, transport, grant, phase, indexes, *, simulated=False):
        if phase != grant.phase or set(indexes) != (
            set() if phase == "indexing" else {name for name, _, _ in grant.scopes}
        ):
            raise ValueError("Corrective indexes must match the grant")
        self.transport, self.grant, self.phase = transport, grant, phase
        self.indexes, self.usage = indexes, transport.usage
        self.mode = "simulated" if simulated else "live"
        self._scope = ContextVar("corrective_query_scope", default=None)
        self._documents = ContextVar("corrective_document_scope", default=None)
        transport.trace = ContextVar("corrective_provider_trace", default=None)
        transport.approval = grant
        transport.require_paid = grant.tier == "paid"
        transport.require_free = grant.tier == "free"
        transport.budget = grant if transport.require_paid else None
        transport.authorized_end = grant.expires_at
        transport.record_attempt = self.record_attempt
        transport.validate_dispatch = self.validate_dispatch
        transport.allow_document_embeddings = phase == "indexing"
        self.embedding = GeminiEmbedding(transport, self, PROFILE)

    @classmethod
    def from_env(cls, phase, indexes):
        grant = ALLOWANCE
        if (
            grant is None
            or phase != grant.phase
            or not grant.starts_at <= time() < grant.expires_at
        ):
            raise ValueError("A separately published corrective grant is required")
        if os.getenv("EKA_CORRECTIVE_TIER") != grant.tier:
            raise ValueError("Select the exact approved Gemini tier")
        key_name = "GEMINI_API_KEY" if grant.tier == "paid" else "EKA_CORRECTIVE_FREE_KEY"
        credential = os.getenv(key_name, "")
        if (
            not re.fullmatch(r"sbx-cs-[A-Za-z0-9_-]{1,121}", credential)
            or digest(credential) != grant.credential_binding
        ):
            raise ValueError("The approved project credential binding is required")
        if grant.tier == "paid":
            transport = CorrectiveTransport.from_env(model=ROUTINE, embedding_profile=PROFILE)
        else:
            _sandbox_proxy()
            check_curl()
            state = Path.home() / ".local/share/eka/eka-corrective-free"
            usage = DevelopmentUsage(state, require_existing=True)

            def wire(url, data, deadline):
                return _request(url, credential, data, deadline)

            transport = CorrectiveTransport(usage, wire, ROUTINE, embedding_profile=PROFILE)
        runtime = cls(transport, grant, phase, indexes)
        runtime.check_active()
        return runtime

    def _check(self, db):
        if not self.grant.starts_at <= time() < self.grant.expires_at or db.execute(
            "SELECT binding, revoked FROM portfolio_r2_grant WHERE reference=?",
            (self.grant.reference,),
        ).fetchone() != (self.grant.binding, 0):
            raise CampaignFailure("forbidden")
        if spend.active(db) != (self.grant.tier == "paid"):
            raise CampaignFailure("spend_policy")
        if self.grant.tier == "paid":
            self.grant.confirm(db)

    def check_active(self):
        quota_file = self.usage.path.parent / CONFIG_FILE
        try:
            if sha256(quota_file.read_bytes()).hexdigest() != self.grant.quota_sha256:
                raise CampaignFailure("quota_policy")
            quotas = ProjectQuotas.load(quota_file.parent)
            if any(
                quotas.quota(model).source != "project_console" or not quotas.quota(model).reference
                for model in (PROFILE.name, *(item.model for item in self.grant.models))
            ):
                raise CampaignFailure("quota_policy")
            with closing(self.usage.connect()) as db:
                self._check(db)
        except OSError:
            raise CampaignFailure("quota_policy") from None

    def _remaining(self, db):
        used = db.execute(
            "SELECT count(*) FROM portfolio_scale_attempt WHERE reference=? AND phase=?",
            (self.grant.reference, self.phase),
        ).fetchone()[0]
        return max(0, self.grant.attempts[PHASES.index(self.phase)] - used)

    def record_attempt(self, db, attempt, _day):
        self._check(db)
        if not self._remaining(db):
            raise CampaignFailure("quota")
        if self.grant.tier == "paid" and self.phase != "owner":
            accounted = db.execute(
                "SELECT coalesce(sum(accounted),0) FROM development_spend"
            ).fetchone()[0]
            if self.grant.cap - accounted < self.grant.owner_floor:
                raise CampaignFailure("spend_limit")
        db.execute(
            "INSERT INTO portfolio_scale_attempt VALUES (?,?,?)",
            (attempt, self.grant.reference, self.phase),
        )

    def usage_summary(self):
        self.check_active()
        with closing(self.usage.connect()) as db:
            return {
                "remaining": self._remaining(db),
                "typical_attempts": 2,
                "reset_at": None,
                "expires_at": datetime.fromtimestamp(self.grant.expires_at, PACIFIC).isoformat(),
                "execution": self.mode,
            }

    def _authorize_inputs(self, profile, store):
        reviewed = {name: stamp for name, stamp, _ in self.grant.scopes}
        inputs = store.index_document_inputs()
        if (
            profile.input_digest != reviewed.get(profile.name)
            or index_input_digest(inputs) != profile.input_digest
        ):
            raise CampaignFailure("forbidden")
        return inputs

    @contextmanager
    def _dispatch(self, guard, deadline):
        with self.transport.single_flight():
            guard()
            guard_token = dispatch_guard.set(guard)
            deadline_token = provider_deadline.set(
                min(deadline, monotonic() + self.grant.expires_at - time())
            )
            trace_token = self.transport.trace.set([])
            try:
                yield
                guard()
            finally:
                self.transport.trace.reset(trace_token)
                provider_deadline.reset(deadline_token)
                dispatch_guard.reset(guard_token)

    @contextmanager
    def browser_query(
        self,
        profile,
        account,
        question,
        firmware,
        consent,
        deadline,
        build,
        store,
        intent,
        applicability,
    ):
        if (
            self.phase not in {"engineering", "owner"}
            or account != PRINCIPAL
            or consent != [self.disclosure]
            or firmware is not None
            or not _safe_text(question, MAX_QUESTION)
        ):
            raise CampaignFailure("forbidden")

        def guard():
            self.check_active()
            if store.current_build(self.embedding) != build:
                raise IndexUnavailable("Corrective index changed during dispatch")

        with self._dispatch(guard, deadline):
            inputs = self._authorize_inputs(profile, store)
            if self.usage_summary()["remaining"] < 2:
                raise CampaignFailure("quota")
            token = self._scope.set(
                QueryAuthorization(
                    profile,
                    question,
                    build,
                    store,
                    intent,
                    applicability,
                    frozenset(
                        indexed_evidence_id(
                            build.namespace,
                            build.corpus_generation,
                            build.index_generation,
                            item.chunk_id,
                        )
                        for item in inputs
                    ),
                )
            )
            try:
                yield
            finally:
                self._scope.reset(token)

    def check_question(self, texts):
        scope = self._scope.get()
        if (
            scope is None
            or texts != (scope.question,)
            or not _safe_text(scope.question, MAX_QUESTION)
        ):
            raise CampaignFailure("forbidden")

    def check_documents(self, documents):
        allowed = self._documents.get()
        if allowed is None or not all(item in allowed for item in documents):
            raise CampaignFailure("forbidden")

    def check_generation(self, request):
        self.check_question((request.question,))
        scope = self._scope.get()
        if (request.intent, request.applicability) != (
            scope.intent,
            scope.applicability,
        ) or request.plan != _hosted_plan(scope.profile.name, scope.question, scope.intent):
            raise CampaignFailure("forbidden")
        ids = tuple(item["evidence_id"] for item in request.evidence)
        if (
            not 1 <= len(ids) <= 12
            or len(set(ids)) != len(ids)
            or not set(ids) <= scope.reviewed_ids
        ):
            raise CampaignFailure("forbidden")
        current = scope.store.revalidate(PRINCIPAL, scope.build, ids)
        for passage, row in zip(request.evidence, current, strict=True):
            if (
                passage != synthesis_passage(scope.profile, row)
                or not scope.profile.eligible(row, scope.applicability, scope.intent)
                or not applicable_passage(scope.intent, scope.question, row)
                or not evidence_is_safe(row)
                or not _safe_text(row["excerpt"], 1200)
            ):
                raise CampaignFailure("forbidden")

    def generate(self, request):
        return _call(self.transport, request)

    def validate_dispatch(self, request, url, encoded):
        reserved = token_reserve(encoded)
        if isinstance(request, EmbeddingRequest):
            if reserved > MAX_EMBEDDING_INPUT:
                raise CampaignFailure("limit")
            if request.task_type == "RETRIEVAL_QUERY":
                self.check_question(request.texts)
            elif (
                request.task_type != "RETRIEVAL_DOCUMENT"
                or not self._documents.get()
                or request.texts[0] not in self._documents.get().texts
            ):
                raise CampaignFailure("forbidden")
        elif isinstance(request, SynthesisInput):
            self.check_generation(request)
            route, routing = request.route, self.grant.routing
            routine = route.reason == "direct evidence lookup"
            expected = (
                (routing.routine_model, routing.routine_thinking)
                if routine
                else (routing.complex_model, routing.complex_thinking)
            )
            if (route.model, route.thinking) != expected or reserved > (
                routing.routine_tokens if routine else routing.complex_tokens
            ):
                raise CampaignFailure("forbidden")
        else:
            raise CampaignFailure("forbidden")
        method, payload = self.transport.encode(request)
        if url != f"{_ENDPOINT}/models/{request.model}:{method}" or encoded != json.dumps(
            payload, separators=(",", ":")
        ):
            raise CampaignFailure("forbidden")

    def details(self, details):
        trace = self.transport.trace.get()
        if not trace:
            return
        for _, model, embedding, _, diagnostics, version in trace:
            if embedding:
                details.update(
                    embedding_model=model,
                    embedding_model_version=version,
                    embedding_input_tokens=diagnostics.get("embedding_input_tokens"),
                )
            else:
                details.update(
                    generation_model=version,
                    finish_reason=diagnostics.get("finish"),
                    input_tokens=diagnostics.get("input_tokens"),
                    output_tokens=diagnostics.get("output_tokens"),
                    thinking_tokens=diagnostics.get("thinking_tokens"),
                )
        if self.grant.tier == "free":
            details["accounting"] = "Approved free project"
        else:
            with closing(self.usage.connect()) as db:
                attempts = [
                    db.execute(
                        "SELECT accounted, reported_input FROM development_spend WHERE attempt_id=?",
                        (row[0],),
                    ).fetchone()
                    for row in trace
                ]
            if not all(attempts):
                raise CampaignFailure("spend_policy")
            held = sum(cost for cost, actual in attempts if actual is None)
            settled = sum(cost for cost, actual in attempts if actual is not None)
            details.update(
                accounting="Reservation held for missing usage"
                if held
                else "Usage accounted at approved rates",
                estimated_cost_usd=settled / 1_000_000_000
                if any(n is not None for _, n in attempts)
                else None,
                reserved_cost_usd=held / 1_000_000_000 if held else None,
            )

    def index(self, profile, database, cache_path, *, seconds=600):
        if self.phase != "indexing":
            raise CampaignFailure("forbidden")
        with VectorStore(database) as store, closing(_open_cache(cache_path)) as cache:
            inputs = self._authorize_inputs(profile, store)
            generation = store.generation

            def guard():
                self.check_active()
                if store.generation != generation:
                    raise IndexUnavailable("Corrective corpus changed during indexing")

            with self._dispatch(guard, monotonic() + seconds):
                token = self._documents.set(ReviewedDocuments(inputs))
                try:
                    embedding = ResumableEmbeddings(self.transport, inputs, cache)
                    return store.build_index(embedding, expected_generation=generation)
                finally:
                    self._documents.reset(token)


class ReviewedDocuments(frozenset):
    def __new__(cls, inputs):
        documents = super().__new__(cls, inputs)
        documents.texts = frozenset(item.text for item in inputs)
        return documents


def prepare_index(profile, corpus, output, *, previous=None, cache_source=None):
    """Stage exact inputs and recover vectors locally. No transport is configured."""
    if output.exists():
        raise ValueError("Choose a fresh hosted staging directory")
    with VectorStore(profile.database, read_only=True) as source:
        inputs = source.index_document_inputs()
    if index_input_digest(inputs) != profile.input_digest:
        raise ValueError("Local corrective input manifest differs from its reviewed lock")
    if (previous or cache_source) and profile.name != WIX:
        raise ValueError("Legacy vectors can only be used for Wix")
    if cache_source is not None:
        with closing(
            sqlite3.connect(cache_source.resolve().as_uri() + "?mode=ro", uri=True)
        ) as cache:
            cached = {
                item: row[0]
                for item in inputs
                if (
                    row := cache.execute(
                        "SELECT vector FROM completed WHERE key=?", (_cache_key(item),)
                    ).fetchone()
                )
            }
    else:
        cached = {}
    indexed = {}
    if previous is not None:
        with VectorStore(previous, read_only=True) as prior:
            indexed = prior.matching_vectors(GeminiEmbedding(None, None, PROFILE), inputs)
    recovered = indexed.keys() - cached.keys()
    reused = dict(indexed)
    for item, vector in cached.items():
        reused_vector = normalize(json.loads(vector), PROFILE.dimension)
        if item in indexed and any(
            abs(a - b) > 1e-10 for a, b in zip(reused_vector, indexed[item], strict=True)
        ):
            raise ValueError("Prior Wix cache and index vectors differ")
        reused[item] = reused_vector
    missing = inputs - reused.keys()
    reservations = [(item.chunk_id, document_reservation(item)) for item in missing]
    packet = {
        "profile": profile.name,
        "input_digest": profile.input_digest,
        "embedding": asdict(PROFILE),
        "provider_approval": None,
        "inputs": len(inputs),
        "cached_reused": len(cached),
        "index_recovered": len(recovered),
        "recovered_chunks": sorted(item.chunk_id for item in recovered),
        "missing": sorted(reservations),
        "input_reservation_tokens": sum(tokens for _, tokens in reservations),
        "maximum_input_reservation": max((tokens for _, tokens in reservations), default=0),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".corrective-", dir=output.parent) as temp:
        stage = Path(temp) / "stage"
        stage.mkdir(mode=0o700)
        with VectorStore(stage / "index.db") as target:
            target.publish(corpus, expected_generation=0)
            if target.index_document_inputs() != inputs:
                raise ValueError("Staged corrective corpus differs from its reviewed lock")
        with closing(_open_cache(stage / "vectors.sqlite3")) as cache, cache:
            cache.execute("CREATE TABLE completed(key TEXT PRIMARY KEY, vector TEXT NOT NULL)")
            cache.executemany(
                "INSERT INTO completed VALUES (?,?)",
                ((_cache_key(item), json.dumps(vector)) for item, vector in reused.items()),
            )
        (stage / "outbound-manifest.json").write_text(
            json.dumps(packet, indent=2) + "\n", encoding="utf-8"
        )
        stage.rename(output)
    return packet


def _cache_key(item):
    return digest([PROFILE.version, item.chunk_id, item.visibility, item.text])


def document_reservation(item):
    _, payload = _request_payload(
        EmbeddingRequest(PROFILE.name, "RETRIEVAL_DOCUMENT", PROFILE.dimension, (item.text,)),
        embedding_profile=PROFILE,
    )
    return token_reserve(json.dumps(payload, separators=(",", ":")))


def main():
    from .knowledge_profiles import load_engine

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stage = commands.add_parser("prepare")
    stage.add_argument("profiles", type=Path)
    stage.add_argument("profile", choices=(EMPLOYEE, WIX))
    stage.add_argument("output", type=Path)
    stage.add_argument("--previous-index", type=Path)
    stage.add_argument("--previous-cache", type=Path)
    index = commands.add_parser("index")
    index.add_argument("profiles", type=Path)
    index.add_argument("profile", choices=(EMPLOYEE, WIX))
    index.add_argument("staging", type=Path)
    args = parser.parse_args()
    profile = load_engine(args.profiles.resolve()).profiles[args.profile]
    if args.command == "prepare":
        packet = prepare_index(
            profile,
            args.profiles.resolve() / args.profile,
            args.output,
            previous=args.previous_index,
            cache_source=args.previous_cache,
        )
        print(
            f"{profile.name}: {packet['inputs']} inputs, {len(packet['missing'])} missing vectors"
        )
    else:
        runtime = CorrectiveRuntime.from_env("indexing", {})
        print(runtime.index(profile, args.staging / "index.db", args.staging / "vectors.sqlite3"))


if __name__ == "__main__":
    main()
