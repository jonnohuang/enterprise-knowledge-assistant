"""Locked customer profile assets and existing policy predicates for offline recovery."""

import re
from dataclasses import dataclass
from hashlib import sha256

from .knowledge import (
    _MERCHANT,
    _NON_US,
    _SHIPPING,
    _SHOPPER,
    _SYSTEM_RECORD,
    EMPLOYEE,
    WIX,
    index_input_digest,
)
from .knowledge_applicability import BENEFITS, plan_year, policy_intent, segment_applicable
from .knowledge_grounding import _source_units
from .knowledge_profiles import INVENTORY, load_profiles
from .local_rag import _ACCOUNT_MESSAGE, _RECORD_STATE
from .portfolio_hosted import PROFILE as GEMINI_EMBEDDING_PROFILE
from .retrieval import VectorStore

RELEASE_SHA256 = {
    EMPLOYEE: "4b3ec13c1415eeea66c370002438667eea1c292d2c665198f48213b5680f6f0e",
    WIX: "d807bcc93893c4213638c18a23e29745ec5cc4236654b46b633fedc524a5b003",
}
HOSTED_SHA256 = {
    EMPLOYEE: "9800f2fe4d55b99b97413b3836894260b729a415d7087e4d4ae468bce9f8e206",
    WIX: "83b0cb983b59f671b1d1726fb27f679f4e07aa18ce8608da64e13945a1e5e118",
}
LOCK_SHA256 = "3991647704d91384263483d9095369a2beb46d1f88cfd057df2807c16eb9437b"


def load_customer_release(path, embedding, *, gemini_indexes=None, vertex_checksums=None):
    if sha256((INVENTORY / "profiles.lock.json").read_bytes()).hexdigest() != LOCK_SHA256:
        raise ValueError("The reviewed customer profile lock changed")
    profiles = load_profiles(path)
    if (
        gemini_indexes is not None
        and vertex_checksums is None
        and embedding.profile != GEMINI_EMBEDDING_PROFILE
    ):
        raise ValueError("The prepared Gemini index requires the exact reviewed embedding profile")
    snapshots = {}
    for name, profile in profiles.items():
        offline = profile.database.read_bytes()
        if sha256(offline).hexdigest() != RELEASE_SHA256[name]:
            raise ValueError("The offline database bytes differ from the approved release")
        index = profile.database
        content = offline
        if gemini_indexes is not None:
            index = gemini_indexes / name / "index.db"
            if index.resolve() != index:
                raise ValueError("The prepared Gemini index must be a canonical path")
            content = index.read_bytes()
            if sha256(content).hexdigest() != (vertex_checksums or HOSTED_SHA256)[name]:
                raise ValueError("The hosted index bytes differ from the approved release")
        with VectorStore(index, read_only=True, snapshot=content) as store:
            store.current_build(embedding)
            if index_input_digest(store.index_document_inputs()) != profile.input_digest:
                raise ValueError("The index inputs differ from the reviewed release")
        snapshots[name] = content
    return profiles, snapshots


@dataclass(frozen=True)
class QuestionPolicy:
    applicability: str
    intent: str = ""
    outcome: str = ""
    message: str | None = None
    guidance: bool = False
    self_service: str = ""

    def permits(self, profile, question, row):
        return (
            profile.eligible(row, self.applicability, self.intent)
            and segment_applicable(self.intent, question, row, row["excerpt"])
            and (not self.self_service or account_guidance(self.self_service, row["excerpt"]))
        )


_ONBOARDING = re.compile(r"\bonboard(?:ing)?\b", re.I)
_TIMELINE = re.compile(r"\b(?:days?|weeks?|timeline|schedule|when|timing|sequence)\b", re.I)
_GENERAL_ONBOARDING_PATH = "content/handbook/people-group/general-onboarding/"


def employee_timeline_source_applies(profile, question, row):
    """Keep general onboarding schedules grounded in general onboarding guidance."""
    if not (_ONBOARDING.search(question) and _TIMELINE.search(question)):
        return True
    source = profile.sources[row["document_id"]]
    if source["path"].startswith(_GENERAL_ONBOARDING_PATH):
        return True
    if source.get("category") == "remote-work" and _ONBOARDING.search(row["title"]):
        return True
    # A named workflow can still answer a question explicitly about that workflow.
    title = row["title"].strip()
    return bool(title and re.search(rf"(?<![\w+]){re.escape(title)}(?![\w+])", question, re.I))


# A request for a personal value cannot be answered from a handbook. A request
# for the steps to look it up can still use the existing self-service path.
_EMPLOYEE_BALANCE_VALUE = re.compile(
    r"^\s*(?:and\s+)?(?:what(?:['’]s| is)|(?:(?:can|could|would) you )?(?:tell|show) me)"
    r"\s+my\s+(?:(?:current|remaining|available|accrued)\s+)*"
    r"(?:pto|paid time off|vacation|sick leave|leave)\s+balance"
    r"(?:\s+(?:today|right now))?\s*[?.!]?\s*$",
    re.I,
)


def question_policy(name, question, *, guidance=False, grounded=False, current_turn=None):
    """Narrow server-selected authority using the existing support and policy predicates."""
    applicability = "us-employee" if name == EMPLOYEE else "public"
    other_product = "wix" if name == EMPLOYEE else "gitlab"
    if re.search(rf"\b{other_product}\b", question, re.I):
        return QuestionPolicy(applicability, outcome="abstained")
    if name == EMPLOYEE and current_turn and _EMPLOYEE_BALANCE_VALUE.fullmatch(current_turn):
        return QuestionPolicy(
            applicability,
            outcome="abstained",
            message=(
                "I can explain the time-off policy, but I can’t see your personal balance. "
                "Ask People Connect which record applies to you."
            ),
        )
    if (name == EMPLOYEE and _SYSTEM_RECORD.search(question)) or _RECORD_STATE.search(question):
        if grounded:
            if (
                name == EMPLOYEE
                and not (_NON_US.search(question) or re.search(r"\bcontractors?\b", question, re.I))
                and re.search(r"\b(?:pto|paid time off|vacation)\b", question, re.I)
            ):
                return QuestionPolicy(
                    applicability,
                    message=(
                        "These sources cannot verify your individual balance. The reviewed handbook "
                        "does not identify a personal PTO balance screen. Ask People Connect which "
                        "time-off record applies to you."
                    ),
                    self_service="pto",
                )
            if (
                name == WIX
                and not _MERCHANT.search(question)
                and re.search(r"\borders?\b", question, re.I)
            ):
                kind = (
                    "shipping"
                    if re.search(
                        r"\b(?:free shipping|shipping (?:cost|charge|options)|shipping applied)\b",
                        question,
                        re.I,
                    )
                    else "order"
                )
                return QuestionPolicy(applicability, message=_ACCOUNT_MESSAGE, self_service=kind)
        if (
            guidance
            and name == WIX
            and _SHIPPING.search(question)
            and not _MERCHANT.search(question)
        ):
            return QuestionPolicy("public", "shopper", message=_ACCOUNT_MESSAGE, guidance=True)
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
    # The legacy overview source list is a relevance shortcut. Framework
    # retrieval can rank every currently authorized source in the profile.
    return QuestionPolicy(applicability)


def record_question(name, question):
    if name == EMPLOYEE:
        return bool(_SYSTEM_RECORD.search(question) or _EMPLOYEE_BALANCE_VALUE.fullmatch(question))
    return bool(_RECORD_STATE.search(question))


def shipping_verification(text):
    """Accept an evidence-backed verification action, never a store or order status."""
    return any(
        re.match(
            r"(?i)^(?:check|review|contact|ask|confirm|verify)\b.{0,300}"
            r"\b(?:checkout|seller|merchant|shipping (?:policy|options))\b",
            unit,
        )
        for unit in _source_units(text)
    )


def account_guidance(kind, text):
    """Select reviewed public verification procedures and avoid personal record assertions."""
    if kind == "pto":
        return bool(
            re.search(r"\bworkday\b", text, re.I)
            and re.search(r"\b(?:PTO|paid time off|vacation) balance\b", text, re.I)
            and re.search(r"\b(?:check|review|view|find|see)\b", text, re.I)
            and not re.search(r"\bpublic holiday balance\b", text, re.I)
        )
    if kind == "shipping":
        return shipping_verification(text)
    if kind != "order":
        return False
    if re.search(
        r"(?i)\bshipping confirmation email\b.{0,150}\btracking number\b.{0,100}\btrack\b",
        text,
    ):
        return True
    return any(
        re.search(
            r"(?i)\b(?:check|review|contact|ask|track|look for)\b.{0,160}"
            r"\b(?:order confirmation|tracking (?:number|link)|seller.*(?:delivery|tracking)|"
            r"merchant.*(?:delivery|tracking))\b",
            unit,
        )
        for unit in _source_units(text)
    )
