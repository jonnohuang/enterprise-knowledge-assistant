"""Shared isolated framework recovery for the customer release and badge fixture."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import monotonic, time

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .corpus import _evidence_payload, _prepare, _principal_params
from .egress import CampaignFailure
from .framework_gemini import GeminiIndexEmbedding, PaidGeminiWire
from .framework_grounded import (
    MAX_MATERIAL_PARTS,
    GroundedProtocolError,
    checked_claims,
    grounded_result,
    incident_source_applies,
    material_question_parts,
    parse_grounded_draft,
    semantic_result,
)
from .framework_pipeline import (
    DEPTH,
    GROUNDED_DEPTH,
    ContextOverflow,
    RequestEvidence,
    frame_json,
    query_engine,
    strict_json,
)
from .framework_profiles import (
    QuestionPolicy,
    load_customer_release,
    question_policy,
    record_question,
    shipping_verification,
    source_scope,
)
from .framework_recording import (
    BADGE_SCOPE,
    CONTINUATION_SCOPE,
    GROUNDED_SCOPE,
    Admission,
    FixtureEmbedding,
    RecordingBinding,
    RecordingControl,
    RecordingScope,
    RecordingTransport,
    WireRequest,
    _request,
)
from .ingest import open_manifest
from .knowledge import EMPLOYEE
from .knowledge_anthropic import MAX_QUESTION as CUSTOMER_QUESTION_LIMIT
from .knowledge_anthropic import eligible as provider_eligible
from .knowledge_grounding import (
    ANSWER_MESSAGE_LENGTH,
    CUSTOMER_CLAIM_LENGTH,
    CUSTOMER_CLAIM_MIN_LENGTH,
    VERTEX_SUPPORT_LIMIT,
    customer_wording,
    resolve_answer,
)
from .knowledge_profiles import SCENARIOS
from .query import Claim, InvalidGeneration, QueryResult, evidence_payload
from .retrieval import EvidenceUnavailable, IndexUnavailable, VectorStore, query_inputs
from .safety import evidence_is_safe, is_public_incident_question, screen
from .sufficiency import terms
from .telemetry import stage

QUESTION = "How do I activate a visitor badge and return it when the visit ends?"
FIXTURE = Path(__file__).with_name("framework_badge")
_FIXTURE_HASHES = {
    "badge-issue.md": "a513386c175bc271c7e97ec2462a9cac296f51d29082f8e13ad415ddca64f5c9",
    "badge-return.md": "ac1b6f4d21882db12f620dd51f2ea541abe8f9d5a377c7e35db17517cd5fa27b",
    "manifest.json": "18fa8efc2ca185c2b42490cb1e3e8486533c5cd753597bebe7a9dc940a8b6eb3",
}
_CREDENTIAL_KEYS = (
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "EKA_VERTEX_ACCESS_TOKEN",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "AWS_ACCESS_KEY_ID",
    "AWS_SESSION_TOKEN",
)


def _require_isolation():
    if any(os.environ.get(name) for name in _CREDENTIAL_KEYS):
        raise ValueError("Framework recording requires a credential-free process")
    try:
        interfaces = {
            row.partition(":")[0].strip()
            for row in Path("/proc/net/dev").read_text().splitlines()[2:]
        }
        routes = Path("/proc/net/route").read_text().splitlines()[1:]
        routes6 = Path("/proc/net/ipv6_route").read_text().splitlines()
    except OSError as exc:
        raise ValueError("Framework recording requires a loopback-only Linux namespace") from exc
    if (
        interfaces != {"lo"}
        or any(row.split()[0] != "lo" for row in routes)
        or any(row.split()[-1] != "lo" for row in routes6)
    ):
        raise ValueError("Framework recording requires denied external egress")


class DraftClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    part: int = Field(ge=1, le=1)
    segment_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    text: str = Field(min_length=16, max_length=330)


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    outcome: str = Field(pattern=r"^(answered|partial|clarified|insufficient|conflict)$")
    message: str = Field(max_length=ANSWER_MESSAGE_LENGTH)
    claims: list[DraftClaim] = Field(max_length=5)


class CustomerClaim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    segment_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    text: str = Field(min_length=CUSTOMER_CLAIM_MIN_LENGTH, max_length=CUSTOMER_CLAIM_LENGTH)
    quote: str = Field(min_length=CUSTOMER_CLAIM_MIN_LENGTH, max_length=CUSTOMER_CLAIM_LENGTH)


class CustomerDraft(Draft):
    claims: list[CustomerClaim] = Field(max_length=5)


class SupportSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    support: int = Field(ge=1, le=VERTEX_SUPPORT_LIMIT)


class VertexCustomerDraft(Draft):
    claims: list[SupportSelection] = Field(max_length=5)


@dataclass(frozen=True)
class RecoveryAnswer:
    result: QueryResult
    details: dict
    publish: Callable[[], None]
    outcome: str
    message: str | None = None
    follow_up_available: bool = False


@dataclass(frozen=True)
class PreviousAnswer:
    request_id: str
    question: str
    admission: Admission
    evidence_ids: tuple[str, ...]
    build: object
    expires: float
    depth: int


def contextual_question(question, recent):
    """Keep the current turn intact and fit a suffix of authorized prior questions."""
    prefix = f"Current question: {question}\nEarlier questions (oldest first):\n"
    history = []
    for prior in reversed(recent[-2:]):
        candidate = prefix + "\n".join([prior, *history])
        if len(candidate) > CUSTOMER_QUESTION_LIMIT or screen(candidate):
            break
        history.insert(0, prior)
    return prefix + "\n".join(history) if history else question


class FrameworkRecovery:
    def __init__(
        self,
        state,
        *,
        surface,
        attempt_limit=None,
        release=None,
        bearer_profile=EMPLOYEE,
        principal="aster-operator",
        gemini_indexes=None,
        gemini_scope=None,
        vertex_scope=None,
        gemini_fixture=None,
        paid_fixture=None,
        grounded=False,
        recording_depth=None,
        natural_recording=False,
    ):
        if recording_depth is not None and (
            recording_depth != DEPTH and (not grounded or recording_depth != 6)
        ):
            raise ValueError("Alternate retrieval depth is limited to the fixed offline comparison")
        self.retrieval_depth = recording_depth or (GROUNDED_DEPTH if grounded else DEPTH)
        self.grounded = grounded
        self._previous_answer: PreviousAnswer | None = None
        self._conversation_request: str | None = None
        self._conversation_key: str | None = None
        self._recent_questions: tuple[PreviousAnswer, ...] = ()
        if grounded and (
            release is None
            or gemini_fixture is None
            or any(item is not None for item in (gemini_scope, vertex_scope, paid_fixture))
        ):
            raise ValueError(
                "Grounded engineering requires a credential-free recording and reviewed release"
            )
        self.hosted_index = gemini_indexes is not None
        selected = sum(
            item is not None for item in (gemini_scope, vertex_scope, gemini_fixture, paid_fixture)
        )
        if (
            (not grounded and self.hosted_index != (selected == 1))
            or selected > 1
            or (self.hosted_index and release is None)
        ):
            raise ValueError("Select a locked Gemini index and exactly one processing binding")
        hosted_embedding = GeminiIndexEmbedding() if self.hosted_index else None
        vertex_checksums = None
        recording_embedding_version = None
        if grounded and self.hosted_index:
            from .framework_vertex_index import VertexIndexEmbedding, verified_provenance

            manifest = strict_json((gemini_indexes / "vertex-provenance.json").read_bytes())
            recording_embedding_version = manifest["model_version_id"]
            vertex_checksums = verified_provenance(
                gemini_indexes,
                "f70ba90a371dd2454be7e21c49b385891b8095fdc483e1cb38c9ea3e59fe2a27",
                recording_embedding_version,
            )
            hosted_embedding = VertexIndexEmbedding()
        if vertex_scope is not None:
            from .framework_vertex import PaidVertexWire
            from .framework_vertex_index import VertexIndexEmbedding

            paid_wire = PaidVertexWire.open(vertex_scope, gemini_indexes)
            hosted_embedding = VertexIndexEmbedding()
            vertex_checksums = paid_wire.verified_indexes
        elif gemini_scope is not None:
            paid_wire = PaidGeminiWire.open(gemini_scope)
        else:
            _require_isolation()
            paid_wire = paid_fixture
        if paid_fixture is not None and (
            not isinstance(paid_fixture, PaidGeminiWire)
            or Path(paid_fixture.scope.paid_state).parent != state.parent
            or Path(paid_fixture.scope.paid_state).name != "simulated-paid"
            or paid_fixture.usage.path.parent != Path(paid_fixture.scope.paid_state)
        ):
            raise ValueError("Paid fixture requires its isolated disposable ledger")
        if paid_fixture is not None and paid_fixture.scope.grounded_qa:
            from .framework_vertex import PaidVertexWire
            from .framework_vertex_index import VertexIndexEmbedding

            if not isinstance(paid_fixture, PaidVertexWire):
                raise ValueError("The functional paid fixture requires the Vertex adapter")
            hosted_embedding = VertexIndexEmbedding()
            vertex_checksums = paid_fixture.verified_indexes
        self.live = paid_wire is not None
        if natural_recording and not (grounded and not self.live and surface == "browser"):
            raise ValueError("Natural conversation recording requires an isolated browser fixture")
        self.product_recovery = (
            surface == "browser"
            and self.live
            and getattr(paid_wire.scope, "product_recovery", False)
        )
        self.natural_conversation = (
            natural_recording
            or self.product_recovery
            or (
                surface == "browser"
                and self.live
                and getattr(paid_wire.scope, "resource_based", False)
            )
        )
        if self.live and paid_wire.scope.grounded_qa:
            self.grounded = True
        if self.grounded and recording_depth is None:
            self.retrieval_depth = GROUNDED_DEPTH
        self.execution = (
            "framework-grounded-recording"
            if self.grounded and paid_fixture is not None
            else "framework-grounded-vertex-live"
            if self.grounded and self.live
            else "framework-grounded-recording"
            if grounded
            else "framework-gemini-paid-test"
            if paid_fixture is not None
            else paid_wire.execution
            if self.live
            else "framework-gemini-fixture"
            if self.hosted_index
            else "framework-recording"
        )
        self.recorded = not self.live or paid_fixture is not None
        self.surface = surface
        self.customer = release is not None
        scope = GROUNDED_SCOPE if grounded else CONTINUATION_SCOPE if self.customer else BADGE_SCOPE
        if self.live:
            grant = paid_wire.scope
            scope = RecordingScope(
                Path(grant.local_state).name,
                paid_wire.processing,
                grant.max_queries,
                grant.max_attempts,
                tuple(grant.profiles),
            )
        if self.customer and (state.name != scope.directory or attempt_limit is not None):
            raise ValueError("Customer mode requires its separately authorized ledger and limits")
        if bearer_profile not in scope.profiles or (
            surface == "browser" and bearer_profile != EMPLOYEE
        ):
            raise ValueError("Invalid server-selected bearer profile")
        if (
            self.live
            and surface == "bearer"
            and (not paid_wire.scope.grounded_qa or paid_wire.scope.prompts)
            and not any(
                item.surface == surface and item.profile == bearer_profile
                for item in paid_wire.scope.prompts
            )
        ):
            raise ValueError("Bearer profile is outside the published live scope")
        self.bearer_profile = bearer_profile
        self.control = RecordingControl(
            state,
            scope.attempt_limit if attempt_limit is None else attempt_limit,
            surface,
            scope=scope,
            principal=principal,
            processing=scope.disclosure,
            live=paid_wire,
        )
        try:
            self.transport = RecordingTransport(
                self.control,
                response_wire=gemini_fixture,
                index_embedding=hosted_embedding,
                paid_wire=paid_wire,
                recording_embedding_version=recording_embedding_version,
            )
            if self.customer:
                self.profiles, self.snapshots = load_customer_release(
                    release,
                    self.transport.index_embedding,
                    gemini_indexes=gemini_indexes,
                    vertex_checksums=vertex_checksums,
                )
            else:
                if any(
                    sha256((FIXTURE / name).read_bytes()).hexdigest() != expected
                    for name, expected in _FIXTURE_HASHES.items()
                ):
                    raise ValueError("The approved recording fixture changed")
                snapshot = self.control.usage.snapshot(
                    frame_json(_FIXTURE_HASHES), self._fixture_snapshot
                )
                self.profiles = {}
                self.snapshots = {EMPLOYEE: snapshot}
                self._evidence_ids = self._verify_fixture_snapshot()
            self.ready()
        except BaseException:
            self.control.close()
            raise

    def close(self):
        self._clear_context()
        self.control.close()

    def _fixture_snapshot(self):
        # Build the historical two-document fixture once. Both surfaces use immutable bytes.
        with VectorStore(self.database) as seed:
            generation = seed.publish(FIXTURE, expected_generation=0)
            seed.build_index(FixtureEmbedding(), expected_generation=generation)
            return seed._db.serialize()

    def _verify_fixture_snapshot(self):
        def identity(chunk_id, row):
            return (
                chunk_id,
                row["document_id"],
                row["version_id"],
                row["title"],
                tuple(row["section"]),
                tuple(row["firmware"]),
                row["start_line"],
                row["end_line"],
                row["excerpt"],
            )

        with open_manifest(FIXTURE) as (fd, _, documents):
            expected = set()
            for document in documents:
                version, metadata, _, chunks = _prepare(fd, document)
                for chunk in chunks:
                    expected.add(
                        identity(
                            chunk["chunk_id"],
                            {
                                "document_id": document["document_id"],
                                "version_id": version,
                                "title": metadata["title"],
                                "firmware": metadata["firmware"],
                                "section": chunk["heading_path"],
                                "start_line": chunk["start_line"],
                                "end_line": chunk["end_line"],
                                "excerpt": chunk["text"],
                            },
                        )
                    )
        with self._store() as store:
            build = store.current_build(FixtureEmbedding())
            candidates = store._candidate_rows(build, _principal_params("aster-operator"), None)
            actual = {identity(row["chunk_id"], _evidence_payload(row)) for row in candidates}
            if actual != expected or len(candidates) != len(expected):
                raise EvidenceUnavailable(
                    "The recording snapshot does not match the authorized fixture"
                )
            return frozenset(row["evidence_id"] for row in candidates)

    @property
    def database(self):
        return Path(":memory:")

    def _store(self, name=EMPLOYEE):
        return VectorStore(self.database, read_only=True, snapshot=self.snapshots[name])

    def ready(self):
        if self.control.worker.closed or type(self.transport) is not RecordingTransport:
            raise CampaignFailure("forbidden")
        self.transport.check_config()
        for name in self.snapshots:
            with self._store(name) as store:
                store.current_build(self.transport.index_embedding)

    def evidence(self, principal, evidence_id, *, name=EMPLOYEE, session=None):
        if self.customer:
            self.control.authorize_evidence(principal, name, session)
        if principal != self.control.principal or (
            not self.customer and evidence_id not in self._evidence_ids
        ):
            return None
        with self._store(name) as store:
            build = store.current_build(self.transport.index_embedding)
            item = store.indexed_evidence(principal, evidence_id)
            if item is None or not evidence_is_safe(item):
                return None
            if self.customer and not self.profiles[name].eligible(
                item, "us-employee" if name == EMPLOYEE else "public", ""
            ):
                return None
            if store.revalidate(principal, build, (evidence_id,), check_firmware=False) != [item]:
                return None
            return evidence_payload(item)

    def _binding(self, flight, guard):
        return RecordingBinding(self.transport, flight, guard)

    def reset_conversation(self, session, *, logout=False):
        with self.control.gate:
            self.control._check_session(session, None)
            if logout:
                self.control.epoch += 1
                self.control.session = None
                self.control.consent_until = 0
            self._clear_context()

    def _clear_context(self):
        self._previous_answer = None
        self._conversation_request = None
        self._conversation_key = None
        self._recent_questions = ()

    def _natural_question(self, key, question, request_id, admission, deadline):
        with self.control.gate:
            self.control.check(admission, deadline)
            if key != self._conversation_key or key is None:
                self._clear_context()
                self._conversation_key = key
            previous = tuple(
                item
                for item in self._recent_questions
                if item.admission == admission and monotonic() < item.expires
            )
            if previous:
                with self._store(admission.profile) as current:
                    previous = tuple(
                        item
                        for item in previous
                        if current.revalidate(admission.principal, item.build, item.evidence_ids)
                    )
            combined = contextual_question(question, tuple(item.question for item in previous))
            self.control.check(admission, deadline)
            self._recent_questions = previous
            self._conversation_request = request_id
            topic_evidence_id = previous[-1].evidence_ids[0] if combined != question else None
            return combined, topic_evidence_id

    def _conversation_question(self, reference, question, request_id, admission, deadline):
        with self.control.gate:
            self.control.check(admission, deadline)
            previous = self._previous_answer
            if previous is not None and (
                previous.admission != admission or monotonic() >= previous.expires
            ):
                self._previous_answer = None
                previous = None
            if reference is not None:
                if previous is None or previous.request_id != reference or previous.depth >= 2:
                    raise CampaignFailure("follow_up_unavailable")
                with self._store(admission.profile) as current:
                    if not current.revalidate(
                        admission.principal, previous.build, previous.evidence_ids
                    ):
                        raise CampaignFailure("follow_up_unavailable")
                combined = "Previous question: " + previous.question + "\nFollow-up: " + question
                if len(combined) > CUSTOMER_QUESTION_LIMIT or screen(combined):
                    raise CampaignFailure("follow_up_unavailable")
                question, depth = combined, previous.depth + 1
            else:
                depth = 0
            self.control.check(admission, deadline)
            self._previous_answer = None
            self._conversation_request = request_id
            return question, depth

    def query(
        self,
        principal,
        question,
        firmware,
        request_id,
        deadline,
        *,
        session=None,
        name=EMPLOYEE,
        follow_up=None,
        conversation_key=None,
    ):
        started = monotonic()
        question = query_inputs(question, firmware)
        if self.customer and len(question) > CUSTOMER_QUESTION_LIMIT:
            raise CampaignFailure("forbidden")
        admission = self.control.admission(principal, session, name)
        if self.product_recovery:
            # The consent expiry already includes the signed session and lease limits.
            deadline = min(deadline, monotonic() + self.control.consent_until - time())
        self.control.check(admission, deadline)
        self.control.bind_prompt(request_id, admission, question, firmware)
        original_question = question
        depth = 0
        topic_evidence_id = None
        if self.natural_conversation:
            question, topic_evidence_id = self._natural_question(
                conversation_key, question, request_id, admission, deadline
            )
        elif self.grounded and self.surface == "browser":
            question, depth = self._conversation_question(
                follow_up, question, request_id, admission, deadline
            )
        elif follow_up is not None:
            raise CampaignFailure("forbidden")
        if not self.customer and (question != QUESTION or firmware is not None):
            raise CampaignFailure("forbidden")
        parts, uncertain = (
            material_question_parts(original_question)
            if self.grounded and not self.natural_conversation
            else ((), False)
        )
        if len(parts) > MAX_MATERIAL_PARTS or uncertain:
            return RecoveryAnswer(
                QueryResult(request_id, "abstained", (), (), "insufficient_evidence"),
                {"execution": self.execution},
                lambda: self.control.check(admission, deadline),
                "clarified",
                "Ask about at most four topics at a time."
                if len(parts) > MAX_MATERIAL_PARTS
                else "List each part of your question separately so I can check all of them.",
            )
        policy = None
        if self.natural_conversation:
            policy = QuestionPolicy("us-employee" if name == EMPLOYEE else "public")
        elif self.customer:
            policy = question_policy(
                name, question, guidance=self.surface == "browser", grounded=self.grounded
            )
        record_parts = tuple(
            number
            for number, part in enumerate(parts, 1)
            if len(parts) > 1 and record_question(name, part)
        )
        if len(parts) > 1 and policy is not None and policy.self_service:
            # A personal-record clause must not suppress ordinary policy in a
            # different clause. Ground each part and withhold its record state.
            policy = type(policy)(policy.applicability)
        flight = WireRequest(
            request_id,
            deadline,
            admission,
            guidance=bool(policy and policy.guidance),
            self_service=policy.self_service if policy else "",
            material_parts=parts,
            original_question=original_question if self.grounded else "",
            semantic_scope=(lambda row: source_scope(self.profiles[name], row))
            if self.natural_conversation
            else None,
            record_parts=record_parts,
        )

        def guard():
            self.control.check(admission, deadline)
            if self.natural_conversation and self._conversation_request != request_id:
                raise CampaignFailure("forbidden")

        def release_policy():
            with self.control.gate:
                guard()

        if policy is not None and policy.outcome:
            self.control.finish(
                request_id,
                trace={
                    "profile": name,
                    "outcome": policy.outcome,
                    "policy_gate": True,
                    "verified_ids": [],
                },
            )
            return RecoveryAnswer(
                QueryResult(request_id, "abstained", (), (), "insufficient_evidence"),
                {"execution": self.execution},
                release_policy,
                policy.outcome,
                policy.message,
            )

        incident_policy = (
            self.grounded
            and not self.natural_conversation
            and is_public_incident_question(question)
        )

        def eligible(row):
            profile = self.profiles[name]
            return (
                (
                    profile.eligible(row, policy.applicability, "")
                    if self.natural_conversation
                    else policy.permits(profile, question, row)
                )
                and (not incident_policy or incident_source_applies(row, question))
                and (not self.hosted_index or provider_eligible(profile, row))
            )

        token = _request.set(flight)
        phase = "retrieval"
        try:
            binding = self._binding(flight, guard)
            with self._store(name) as store:
                evidence = RequestEvidence(
                    store,
                    binding.embedding(question),
                    principal,
                    question,
                    firmware,
                    eligible=eligible if self.customer else None,
                    fits_context=binding.fits_synthesis if self.grounded else None,
                    current_question=original_question if self.natural_conversation else None,
                    topic_evidence_id=topic_evidence_id,
                    depth=self.retrieval_depth,
                    context_bytes=self.transport.structured_request_bytes,
                )
                flight.evidence = evidence
                if self.customer:
                    evidence.trace.update(profile=name, execution=self.execution)
                    if self.grounded:
                        evidence.trace["retrieval_depth"] = self.retrieval_depth
                        key = "context_supplied" if self.natural_conversation else "follow_up"
                        evidence.trace[key] = question != original_question

                def generate(prompt):
                    nonlocal phase
                    phase = "context_frame"
                    if self.grounded:
                        evidence.trace["retrieval_ms"] = round((monotonic() - started) * 1000)
                    guard()
                    rendered_question, rows = evidence.decode_render(prompt)
                    phase = "provider_generation"
                    result = binding.complete(rendered_question, rows)
                    phase = "framework_response"
                    return result

                engine = query_engine(evidence, generate)
                claims = rows = ()
                coverage = ("unsupported",) * len(parts)
                outcome, reason, message = "abstained", "insufficient_evidence", None
                try:
                    response = engine.query(question)
                    if evidence.offered:
                        phase = "source_revalidation"
                        rows = evidence.current_rows(evidence.offered)
                        phase = "draft_json"
                        raw = strict_json(str(response))
                        phase = "draft_validation"
                        if self.grounded:
                            draft = parse_grounded_draft(
                                raw, flight.payload, indexed_spans=flight.indexed_spans
                            )
                            semantic = self.natural_conversation
                            parts = flight.material_parts
                            draft, candidates = checked_claims(
                                draft,
                                rows,
                                parts=(original_question,) if semantic else parts,
                                question="" if semantic else question,
                                self_service=flight.self_service,
                                audience=policy.applicability,
                                options=flight.payload.get("anchor_options", ()),
                                record_parts=record_parts,
                            )
                            evidence.trace.update(
                                draft_outcome=draft.outcome, draft_claims=len(candidates)
                            )
                            phase = "semantic_verification"
                            verification, verdict_binding = (
                                binding.verify(draft, rows) if candidates else (None, None)
                            )
                            if verdict_binding:
                                evidence.trace["verification_binding"] = verdict_binding
                            if semantic:
                                claims, outcome, reason, message = semantic_result(
                                    draft,
                                    candidates,
                                    verification,
                                    binding=verdict_binding,
                                    personal_record=raw["outcome"] == "personal_record",
                                )
                            else:
                                claims, outcome, reason, message, coverage = grounded_result(
                                    draft,
                                    candidates,
                                    verification,
                                    parts=parts,
                                    binding=verdict_binding,
                                    self_service=bool(flight.self_service),
                                )
                        elif self.customer:
                            if flight.support_options is not None:
                                raw = _selected_vertex_claims(raw, flight.support_options)
                                evidence.trace.update(
                                    draft_outcome=raw["outcome"],
                                    draft_claims=len(raw["claims"]),
                                    draft_has_message=bool(raw["message"]),
                                )
                            claims, outcome, reason, message = _customer_result(
                                raw, rows, question, guidance=policy.guidance
                            )
                        else:
                            claims, reason = _badge_result(raw, rows, evidence.offered)
                            outcome = "answered" if claims else "abstained"
                except ContextOverflow as exc:
                    evidence.trace["context_overflow"] = True
                    if exc.measurement:
                        evidence.trace["overflow_measurement"] = exc.measurement
                    if self.grounded:
                        evidence.trace["context_overflow_stage"] = phase
                        outcome = "context_limited"
                        coverage = ("uncertain",) * len(parts)
                        message = "The applicable material exceeds the context limit. Ask about one part at a time."
                except ValidationError as exc:
                    evidence.trace["schema_violations"] = _schema_violations(exc)
                    raise InvalidGeneration("Structured draft failed validation") from exc
                except ValueError as exc:
                    raise InvalidGeneration("Invalid framework prompt or model output") from exc
                phase = "result_construction"
                if reason == "unverified_grounding":
                    evidence.trace["withheld_reason"] = reason
                if policy is not None and (policy.guidance or policy.self_service):
                    if outcome != "context_limited":
                        message = policy.message
                        outcome = "partial" if claims else "abstained"
                guard()
                build = evidence.build
                used = {key for claim in claims for key in claim.evidence_ids}
                verified = tuple(
                    evidence_payload(row) for row in rows if row["evidence_id"] in used
                )
                result = QueryResult(
                    request_id,
                    "answered" if claims else "abstained",
                    claims,
                    verified,
                    None if claims else reason,
                )
                evidence.trace["verified"] = len(verified)
                if self.customer:
                    evidence.trace.update(
                        verified_ids=[row.evidence_id for row in verified],
                        verified_claim_ids=[list(claim.evidence_ids) for claim in claims],
                        outcome=outcome,
                        policy_guidance=policy.guidance,
                        elapsed_ms=round((monotonic() - started) * 1000),
                    )
                details = {
                    "execution": self.execution,
                    "citation_integrity": bool(claims),
                    "passages_used": len(evidence.trace["offered_ids"])
                    if self.grounded
                    else len(evidence.offered),
                    "accounting": "Synthetic recording" if self.recorded else "Provider accounting",
                }

            if self.grounded:
                trace = evidence.trace
                trace["material_coverage"] = list(coverage)
                details.update(
                    material_coverage=list(coverage) if len(parts) > 1 else None,
                    material_parts=[part if not screen(part) else "" for part in parts]
                    if len(parts) > 1
                    else None,
                    answer_style="Verified synthesis",
                    checked_statements=len(claims),
                    generation_model=self.transport.model,
                    embedding_model=self.transport.embedding_profile.name,
                    authorized_candidates=trace["authorized_candidates"],
                    retrieval_ms=trace.get("retrieval_ms"),
                    embedding_ms=trace.get("embedding_wire_ms"),
                    generation_ms=trace.get("generation_wire_ms"),
                    verification_ms=trace.get("verification_wire_ms"),
                    total_ms=trace["elapsed_ms"],
                    stage_starts=sum(
                        f"{name}_wire_sha256" in trace
                        for name in ("embedding", "generation", "verification")
                    ),
                )
                for stage_name in ("embedding", "generation", "verification"):
                    if tokens := trace.get(f"{stage_name}_tokens"):
                        inputs, outputs = tokens
                        details[f"{stage_name}_input_tokens"] = inputs
                        details[f"{stage_name}_output_tokens"] = outputs

            follow_up_available = (
                bool(verified)
                and self.grounded
                and self.surface == "browser"
                and depth < 2
                and not flight.self_service
                and not screen(original_question)
            )

            def publish():
                with (
                    stage("citation_revalidation"),
                    self.control.gate,
                    self._store(name) as current,
                ):
                    guard()
                    actual = current.revalidate(
                        principal,
                        build,
                        tuple(item.evidence_id for item in verified),
                        firmware=firmware,
                    )
                    if tuple(evidence_payload(row) for row in actual) != verified or (
                        self.customer and any(not eligible(row) for row in actual)
                    ):
                        raise EvidenceUnavailable("Evidence changed before response admission")
                    guard()
                    if follow_up_available and self._conversation_request == request_id:
                        prior = PreviousAnswer(
                            request_id,
                            original_question,
                            admission,
                            tuple(item.evidence_id for item in verified),
                            build,
                            monotonic() + 300,
                            depth,
                        )
                        if self.natural_conversation and conversation_key is not None:
                            self._recent_questions = (*self._recent_questions[-1:], prior)
                        elif not self.natural_conversation:
                            self._previous_answer = prior

            return RecoveryAnswer(
                result,
                details,
                publish,
                outcome,
                message,
                follow_up_available and not self.natural_conversation,
            )
        except (CampaignFailure, InvalidGeneration, IndexUnavailable, TimeoutError) as exc:
            if flight.evidence is not None:
                reason = exc.reason if isinstance(exc, CampaignFailure) else type(exc).__name__
                flight.evidence.trace.update(failure_stage=phase, failure_reason=reason)
                if isinstance(exc, GroundedProtocolError):
                    flight.evidence.trace["failure_rule"] = exc.rule
            raise
        finally:
            if flight.evidence is not None:
                self.control.finish(request_id, trace=flight.evidence.trace)
            _request.reset(token)

    def samples(self):
        if self.customer:
            return {
                "mode": "knowledge-framework-gemini"
                if self.live
                else "knowledge-framework-recording",
                "bearer_browser": True,
                "external_consent": self.control.processing,
                "max_question": CUSTOMER_QUESTION_LIMIT,
                "provider_name": self.control.live.provider_name
                if self.live
                else "Offline recording",
                "recording_consent": not self.live,
                "framework_consent": True,
                "conversation_reset": self.grounded and self.surface == "browser",
                "natural_conversation": self.natural_conversation,
                "scenarios": [
                    scenario
                    for scenario in SCENARIOS
                    if scenario["id"] in self.control.scope.profiles
                ],
            }
        return {
            "mode": "knowledge-framework-recording",
            "bearer_browser": True,
            "external_consent": "eka-framework-b-recording-v1",
            "max_question": len(QUESTION),
            "provider_name": "Gemini-shaped recording",
            "recording_consent": True,
            "scenarios": [
                {
                    "id": EMPLOYEE,
                    "title": "Visitor badges",
                    "description": "Synthetic badge procedures",
                    "source": "Fixture notes",
                    "source_url": "/data-notices.txt",
                    "placeholder": QUESTION,
                    "questions": [
                        {"label": "Activate and return a visitor badge", "question": QUESTION}
                    ],
                }
            ],
        }


def _badge_result(raw, rows, offered):
    draft = Draft.model_validate(raw).model_dump()
    claimed = tuple(item["segment_id"] for item in draft["claims"])
    if not claimed and not draft["message"]:
        if draft["outcome"] == "conflict":
            return (), "conflicting_evidence"
        if draft["outcome"] == "insufficient":
            return (), "insufficient_evidence"
    if (
        draft["outcome"] == "answered"
        and not draft["message"]
        and (len(set(claimed)) == len(claimed) and set(claimed) == set(offered))
    ):
        resolved, missing = resolve_answer(
            draft,
            rows,
            1,
            offered_ids=offered,
            relevant=lambda _, row, text: row["document_id"] in {"badge-issue", "badge-return"},
            whole_chunks=True,
        )
        if not missing and len(resolved) == 2 and all(item.synthesized for item in resolved):
            return tuple(item.claim for item in resolved), None
    return (), "unverified_grounding"


def _schema_violations(error):
    # Never include input, context, messages or unknown model-supplied field names.
    checks = {
        "missing",
        "extra_forbidden",
        "string_too_short",
        "string_too_long",
        "string_pattern_mismatch",
        "string_type",
        "list_type",
        "too_long",
        "model_type",
        "too_short",
        "literal_error",
        "int_type",
    }
    return sorted(
        {
            item["type"] if item["type"] in checks else "other"
            for item in error.errors(include_input=False, include_context=False, include_url=False)
        }
    )


def _selected_vertex_claims(raw, supports):
    draft = VertexCustomerDraft.model_validate(raw)
    selections = [item.support for item in draft.claims]
    if len(set(selections)) != len(selections) or any(
        index > len(supports) for index in selections
    ):
        raise ValueError("Structured draft selected an unavailable or duplicate source unit")
    claims = [
        {"segment_id": item.segment_id, "quote": item.quote, "text": item.text}
        for item in (supports[index - 1] for index in selections)
    ]
    return {"outcome": draft.outcome, "message": draft.message, "claims": claims}


def _customer_result(raw, rows, question, *, guidance=False):
    draft = CustomerDraft.model_validate(raw)
    failure = (), "abstained", "unverified_grounding", None
    if not draft.claims:
        if (
            draft.outcome == "clarified"
            and draft.message.endswith("?")
            and not screen(draft.message)
        ):
            return (), "clarified", "insufficient_evidence", draft.message
        if not draft.message and draft.outcome in {"insufficient", "conflict"}:
            reason = (
                "conflicting_evidence" if draft.outcome == "conflict" else "insufficient_evidence"
            )
            return (), "abstained", reason, None
        return failure
    if draft.message or draft.outcome not in {"answered", "partial"}:
        return failure
    by_id = {row["evidence_id"]: row for row in rows}
    claims = []
    question_terms = terms(question)
    for item in draft.claims:
        source = by_id.get(item.segment_id)
        if (
            source is None
            or not customer_wording(item.text, item.quote, source["excerpt"])
            or not (guidance or question_terms & terms(item.quote))
        ):
            return failure
        if not guidance or shipping_verification(item.quote):
            claims.append(Claim(item.text.strip(), (item.segment_id,)))
    if not claims or len(set(claims)) != len(claims):
        return failure
    message = (
        "Only part of the question was supported by the verified passages."
        if draft.outcome == "partial"
        else None
    )
    return tuple(claims), draft.outcome, None, message
