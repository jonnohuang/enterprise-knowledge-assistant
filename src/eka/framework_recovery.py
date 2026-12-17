"""Single-workflow recording configuration for the EKA framework recovery."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .corpus import _evidence_payload, _prepare, _principal_params
from .egress import CampaignFailure
from .framework_pipeline import (
    ContextOverflow,
    RequestEvidence,
    frame_json,
    query_engine,
    strict_json,
)
from .framework_recording import (
    MAX_WIRE_CALLS,
    FixtureEmbedding,
    RecordingControl,
    RecordingTransport,
    WireRequest,
    _request,
    decode_payload,
)
from .hosted import GeminiEmbedding
from .ingest import open_manifest
from .knowledge import EMPLOYEE
from .knowledge_gemini import (
    MAX_OUTPUT,
    ExactEmbeddingQuestion,
    GeminiStructuredGenerator,
    _query_call,
)
from .knowledge_grounding import ANSWER_INSTRUCTION, ANSWER_SCHEMA, resolve_answer
from .query import InvalidGeneration, QueryResult, evidence_payload
from .retrieval import EvidenceUnavailable, VectorStore, query_inputs
from .safety import evidence_is_safe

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
    message: str = Field(max_length=200)
    claims: list[DraftClaim] = Field(max_length=5)


@dataclass(frozen=True)
class RecoveryAnswer:
    result: QueryResult
    details: dict
    publish: Callable[[], None]


class FrameworkRecovery:
    def __init__(self, state, *, surface, attempt_limit=MAX_WIRE_CALLS):
        _require_isolation()
        self.surface = surface
        self.control = RecordingControl(state, attempt_limit, surface)
        try:
            if any(
                sha256((FIXTURE / name).read_bytes()).hexdigest() != expected
                for name, expected in _FIXTURE_HASHES.items()
            ):
                raise ValueError("The approved recording fixture changed")
            self.transport = RecordingTransport(self.control)
            self._snapshot = self.control.usage.snapshot(
                frame_json(_FIXTURE_HASHES), self._fixture_snapshot
            )
            self._evidence_ids = self._verify_fixture_snapshot()
            self.ready()
        except BaseException:
            self.control.close()
            raise

    def close(self):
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

    def _store(self):
        return VectorStore(self.database, read_only=True, snapshot=self._snapshot)

    def ready(self):
        if self.control.worker.closed or type(self.transport) is not RecordingTransport:
            raise CampaignFailure("forbidden")
        self.transport.check_config()
        with self._store() as store:
            store.current_build(FixtureEmbedding())

    def evidence(self, principal, evidence_id):
        if evidence_id not in self._evidence_ids:
            return None
        with self._store() as store:
            build = store.current_build(FixtureEmbedding())
            item = store.indexed_evidence(principal, evidence_id)
            if item is None or not evidence_is_safe(item):
                return None
            if store.revalidate(principal, build, (evidence_id,), check_firmware=False) != [item]:
                return None
            return evidence_payload(item)

    def query(self, principal, question, firmware, request_id, deadline, *, session=None):
        question = query_inputs(question, firmware)
        admission = self.control.admission(principal, session)
        self.control.check(admission, deadline)
        if question != QUESTION or firmware is not None:
            raise CampaignFailure("forbidden")
        flight = WireRequest(request_id, deadline, admission)
        token = _request.set(flight)

        def guard():
            self.control.check(admission, deadline)

        def embedding_call(request, *, timeout_seconds):
            return _query_call(self.transport, request, guard, None, deadline, timeout_seconds)

        embedding = GeminiEmbedding(
            embedding_call, ExactEmbeddingQuestion(question), FixtureEmbedding.profile
        )
        generator = GeminiStructuredGenerator(self.transport, guard, None)
        try:
            with self._store() as store:
                evidence = RequestEvidence(store, embedding, principal, question, firmware)
                flight.evidence = evidence

                def generate(prompt):
                    guard()
                    rendered_question, rows = evidence.decode_render(prompt)
                    payload = {
                        "profile": EMPLOYEE,
                        "question": rendered_question,
                        "parts": [{"part": 1, "search": rendered_question, "procedure": True}],
                        "evidence": [
                            {
                                "source": row["id"],
                                "text": row["text"],
                                "title": "",
                                "section": [],
                                "parts": [1],
                            }
                            for row in rows
                        ],
                    }
                    # The reviewed structure is bijective: the labels already are authoritative IDs.
                    if decode_payload(payload) != (question, rows):
                        raise CampaignFailure("forbidden")
                    flight.rendered = (question, rows)
                    flight.payload = payload
                    return frame_json(
                        generator.generate(
                            ANSWER_INSTRUCTION,
                            payload,
                            ANSWER_SCHEMA,
                            max_tokens=MAX_OUTPUT,
                            deadline=deadline,
                        )
                    )

                engine = query_engine(evidence, generate)
                reason = "insufficient_evidence"
                claims = rows = ()
                try:
                    response = engine.query(question)
                    if evidence.offered:
                        draft = Draft.model_validate(strict_json(str(response))).model_dump()
                        rows = evidence.current_rows(evidence.offered)
                        claim_ids = tuple(item["segment_id"] for item in draft["claims"])
                        if (
                            draft["outcome"] == "conflict"
                            and not claim_ids
                            and not draft["message"]
                        ):
                            reason = "conflicting_evidence"
                        elif (
                            draft["outcome"] == "answered"
                            and not draft["message"]
                            and (
                                len(set(claim_ids)) == len(claim_ids)
                                and set(claim_ids) == set(evidence.offered)
                            )
                        ):
                            resolved, missing = resolve_answer(
                                draft,
                                rows,
                                1,
                                offered_ids=evidence.offered,
                                relevant=lambda _, row, text: (
                                    row["document_id"] in {"badge-issue", "badge-return"}
                                ),
                                whole_chunks=True,
                            )
                            if (
                                not missing
                                and len(resolved) == 2
                                and all(item.synthesized for item in resolved)
                            ):
                                claims = tuple(item.claim for item in resolved)
                            else:
                                reason = "unverified_grounding"
                        elif draft["outcome"] != "insufficient" or claim_ids or draft["message"]:
                            reason = "unverified_grounding"
                except ContextOverflow:
                    pass
                except ValueError as exc:
                    raise InvalidGeneration("Invalid framework prompt or model output") from exc
                guard()
                build = evidence.build
                verified = tuple(evidence_payload(row) for row in rows) if claims else ()
                result = QueryResult(
                    request_id,
                    "answered" if claims else "abstained",
                    claims,
                    verified,
                    None if claims else reason,
                )
                evidence.trace["verified"] = len(verified)
                details = {
                    "execution": "framework-recording",
                    "citation_integrity": bool(claims),
                    "passages_used": len(evidence.offered),
                    "accounting": "Synthetic recording",
                }

            def publish():
                with self.control.gate, self._store() as current:
                    guard()
                    rows = current.revalidate(
                        principal, build, tuple(item.evidence_id for item in verified)
                    )
                    if tuple(evidence_payload(row) for row in rows) != verified:
                        raise EvidenceUnavailable("Evidence changed before response admission")
                    guard()

            return RecoveryAnswer(result, details, publish)
        finally:
            if flight.evidence is not None:
                self.control.finish(request_id, trace=flight.evidence.trace)
            _request.reset(token)

    def samples(self):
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
