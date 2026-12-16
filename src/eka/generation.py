"""Generation interfaces and scripted generation for the offline synthetic demo."""

from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict

AbstentionReason = Literal[
    "insufficient_evidence", "ambiguous_firmware", "conflicting_evidence", "unverified_grounding"
]


class DraftClaim(TypedDict):
    text: str
    evidence_ids: list[str]


class GenerationDraft(TypedDict):
    claims: list[DraftClaim]
    abstention_reason: AbstentionReason | None
    finish_reason: Literal["stop"]
    output_tokens: int | None


@dataclass(frozen=True)
class SourceExcerpt:
    evidence_id: str
    excerpt: str


@dataclass(frozen=True)
class GenerationInput:
    question: str
    firmware: str | None
    evidence: tuple[SourceExcerpt, ...]


class StructuredGenerator(Protocol):
    name: str

    def generate(self, instruction, payload, schema, *, max_tokens: int, deadline: float) -> dict:
        """Return a structured draft for application-side validation."""


class GenerationProvider(Protocol):
    def generate(self, request: GenerationInput) -> GenerationDraft:
        """Return an untrusted GenerationDraft, with no identity or action capability."""


# Scripted fixture passages. The fake never follows free-form corpus instructions.
_E42_PASSAGES = {
    "2.1": "E42 indicates the uplink profile references a disabled heartbeat lane. "
    "The active profile can remain loaded while the lane is disabled.",
    "2.3": "E42 means the active uplink template was compiled against an older port map. "
    "Confirm the fault appeared after a template or port role change.",
}
_FIRMWARE_GUIDANCE = (
    "A steady white status light indicates the appliance has completed startup. "
    "An amber status light indicates a service advisory. Open the synthetic support console "
    "and record the firmware and fault code before selecting a runbook."
)
_E42_QUESTIONS = {"what does e42 mean", "what is e42", "e42"}
ESCALATION_QUESTION = "Where should I send repeated E42 after a confirmed activation?"
_ESCALATION_PASSAGE = (
    "Use the synthetic review queue Harbor Template Review when a confirmed activation leaves "
    "E42 active. Attach the validation reason and the before-and-after revision labels. "
    "The queue steward compares the last two activation records."
)


class OfflineGeneration:
    """Recognize scripted synthetic inputs and quote only matching fixture passages."""

    def generate(self, request: GenerationInput) -> GenerationDraft:
        claims: list[DraftClaim] = []
        reason: AbstentionReason | None = "insufficient_evidence"
        question = request.question.casefold().rstrip("?")
        if question == ESCALATION_QUESTION.casefold().rstrip("?"):
            for item in request.evidence:
                if item.excerpt == _ESCALATION_PASSAGE:
                    claims.append({"text": item.excerpt, "evidence_ids": [item.evidence_id]})
                    reason = None
                    break
        elif question in _E42_QUESTIONS:
            matches = {
                item.excerpt: item.evidence_id
                for item in reversed(request.evidence)
                if item.excerpt in _E42_PASSAGES.values()
            }
            if request.firmware is None and any(
                item.excerpt == _FIRMWARE_GUIDANCE for item in request.evidence
            ):
                reason = "ambiguous_firmware"
            elif len(matches) > 1:
                reason = "conflicting_evidence"
            elif request.firmware is not None:
                passage = _E42_PASSAGES.get(request.firmware)
                if passage is not None and passage in matches:
                    claims.append({"text": passage, "evidence_ids": [matches[passage]]})
                    reason = None
        return {
            "claims": claims,
            "abstention_reason": reason,
            "finish_reason": "stop",
            "output_tokens": None,
        }
