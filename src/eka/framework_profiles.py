"""Locked customer profile assets and existing policy predicates for offline recovery."""

import re
from dataclasses import dataclass
from hashlib import sha256

from .knowledge import (
    _MERCHANT,
    _NON_US,
    _OVERVIEW,
    _SHIPPING,
    _SHOPPER,
    _SYSTEM_RECORD,
    EMPLOYEE,
    WIX,
    index_input_digest,
)
from .knowledge_applicability import BENEFITS, plan_year, policy_intent, segment_applicable
from .knowledge_profiles import INVENTORY, load_profiles
from .local_rag import _ACCOUNT_MESSAGE, _RECORD_STATE
from .retrieval import VectorStore

RELEASE_SHA256 = {
    EMPLOYEE: "4b3ec13c1415eeea66c370002438667eea1c292d2c665198f48213b5680f6f0e",
    WIX: "d807bcc93893c4213638c18a23e29745ec5cc4236654b46b633fedc524a5b003",
}
LOCK_SHA256 = "3991647704d91384263483d9095369a2beb46d1f88cfd057df2807c16eb9437b"


def load_customer_release(path, embedding):
    if sha256((INVENTORY / "profiles.lock.json").read_bytes()).hexdigest() != LOCK_SHA256:
        raise ValueError("The reviewed customer profile lock changed")
    profiles = load_profiles(path)
    snapshots = {}
    for name, profile in profiles.items():
        content = profile.database.read_bytes()
        if sha256(content).hexdigest() != RELEASE_SHA256[name]:
            raise ValueError("The offline database bytes differ from the approved release")
        with VectorStore(profile.database, read_only=True, snapshot=content) as store:
            store.current_build(embedding)
            if index_input_digest(store.index_document_inputs()) != profile.input_digest:
                raise ValueError("The offline index inputs differ from the reviewed release")
        snapshots[name] = content
    return profiles, snapshots


@dataclass(frozen=True)
class QuestionPolicy:
    applicability: str
    intent: str = ""
    outcome: str = ""
    message: str | None = None

    def permits(self, profile, question, row):
        return profile.eligible(row, self.applicability, self.intent) and segment_applicable(
            self.intent, question, row, row["excerpt"]
        )


def question_policy(name, question):
    """Narrow server-selected authority using the existing support and policy predicates."""
    applicability = "us-employee" if name == EMPLOYEE else "public"
    other_product = "wix" if name == EMPLOYEE else "gitlab"
    if re.search(rf"\b{other_product}\b", question, re.I):
        return QuestionPolicy(applicability, outcome="abstained")
    if (name == EMPLOYEE and _SYSTEM_RECORD.search(question)) or _RECORD_STATE.search(question):
        return QuestionPolicy(applicability, outcome="abstained", message=_ACCOUNT_MESSAGE)
    if name == EMPLOYEE:
        if _NON_US.search(question) or re.search(r"\bcontractors?\b", question, re.I):
            applicability = "other-worker"
            if re.search(
                r"\b(?:leave|pto|holiday|pay|benefit|insurance|retirement)\w*\b", question, re.I
            ):
                return QuestionPolicy(
                    applicability,
                    outcome="abstained",
                    message=(
                        "This snapshot covers US employees and global guidance. Check the policy for "
                        "your worker classification and location with your People team."
                    ),
                )
        if re.search(
            r"\b(?:away|absence)\b.{0,40}\b(?:weeks?|days?)\b", question, re.I
        ) and not re.search(r"\b(?:pto|vacation|sick|leave)\b", question, re.I):
            return QuestionPolicy(
                applicability,
                outcome="clarified",
                message=(
                    "Is this about planned vacation or PTO, sick time, or a formal leave of absence?"
                ),
            )
        intent = policy_intent(question)
        if intent == BENEFITS and plan_year(question) is None:
            return QuestionPolicy(
                applicability,
                outcome="clarified",
                message="Which benefits plan year should I look up?",
            )
        if intent:
            return QuestionPolicy(applicability, intent)
    elif _SHIPPING.search(question):
        merchant, shopper = bool(_MERCHANT.search(question)), bool(_SHOPPER.search(question))
        if merchant != shopper:
            return QuestionPolicy(applicability, "merchant" if merchant else "shopper")
        return QuestionPolicy(
            applicability,
            outcome="clarified",
            message=(
                "Are you setting shipping rules for a Wix store or checking shipping as a shopper?"
            ),
        )
    return QuestionPolicy(
        applicability, "company-overview" if _OVERVIEW.fullmatch(question) else ""
    )
