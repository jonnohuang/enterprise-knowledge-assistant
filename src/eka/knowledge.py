"""Profile-isolated retrieval, synthesis contract and offline execution."""

import re
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field, replace
from itertools import zip_longest
from pathlib import Path
from time import monotonic

from .development_quota import REQUEST_BYTES, token_reserve
from .embeddings import OfflineEmbedding
from .gemini_http import _request_payload
from .generation import AbstentionReason, GenerationInput
from .hosted import GenerationRequest
from .ingest import canonical_json, digest
from .knowledge_applicability import (
    BENEFITS,
    FILING_LIMIT,
    PARENTAL_FILING,
    PLAN_LIMIT,
    PURCHASE_LIMIT,
    TEAM_PURCHASE,
    asks_filing,
    plan_year,
    policy_intent,
    segment_applicable,
    team_intake,
    team_source,
    us_filing_step,
)
from .knowledge_grounding import INSTRUCTION as SYNTHESIS_INSTRUCTION
from .knowledge_grounding import SCHEMA as SYNTHESIS_SCHEMA
from .knowledge_grounding import select_segments, source_segments
from .query import Claim, QueryResult, evidence_payload
from .retrieval import IndexUnavailable, RetrievalStrategy, VectorStore
from .safety import evidence_is_safe, screen
from .sufficiency import terms
from .telemetry import event, stage

EMPLOYEE = "employee-knowledge"
WIX = "wix-support"
ROUTINE = "gemini-3.1-flash-lite"
COMPLEX = "gemini-3.8-flash"
SYNTHESIS_OUTPUT_LIMIT = 2048
_EQUIPMENT = r"\b(?:notebook|laptop|computer|workstation)\b"
_REPAIR = (
    r"\b(?:brok\w*|breaks?|repair\w*|damaged|faulty|stop(?:s|ped)? charging|"
    r"(?:will not|won['’]t) charge)\b"
)
_IT_SUPPORT = (
    r"\b(?:help from it|it (?:help|support)|technical support|support ticket|"
    r"helpdesk|help desk|service desk)\b"
)
_SUPPORT_DESTINATION = re.compile(
    r"\b(?:issue tracker|it break\s*[/–-]\s*fix|compass app|it support request platform)\b",
    re.I,
)
# The reviewed hierarchy identifies organization-wide helpdesk guidance.
_IT_SERVICE_ROOTS = ("/corporate-it/_index.md", "/corporate-it/end-user-services/_index.md")
_DURATION_REQUEST = re.compile(r"\b(?:duration|how long|length|entitlement)\b", re.I)
_DURATION_VALUE = re.compile(r"\b\d+[- ](?:hours?|days?|weeks?|months?|years?)\b", re.I)

# Synonyms inform ranking. They never determine whether a question is admitted.
_SYNONYMS = (
    (
        r"\b(?:pto|holidays?|vacation|annual leave|days? off|time away|time off|take off)\b",
        "pto vacation holiday time off",
    ),
    (
        r"\b(?:log|record|enter|request|submit|put in)\b.{0,60}"
        r"\b(?:leave|pto|take off|time off|vacation|days? off)\b",
        "workday enter log pto absence",
    ),
    (
        r"\b(?:approval|approved|permission|consecutive|straight days)\b",
        "approval permission consecutive",
    ),
    (r"\b(?:duration|how long|length|entitlement)\b", "weeks days duration entitlement"),
    (
        r"\b(?:expenses?|receipts?|claiming back|repay|reimburs\w*)\b",
        "expense reimbursement receipt navan",
    ),
    (r"\b(?:lost|missing|no)\b.{0,32}\breceipt\b", "missing receipt affidavit"),
    (r"\b(?:airfare|flights?|airline|fly|flying)\b", "airfare flights travel book navan"),
    (r"\b(?:arrange|book|buy)\b.{0,25}\b(?:flights?|airfare)\b", "book navan airfare"),
    (_EQUIPMENT, "laptop equipment hardware"),
    (_REPAIR, "repair repairs damage replacement broken"),
    (_IT_SUPPORT, "technical support helpdesk compass break-fix"),
    (
        r"\b(?:career|upskill|course|training|professional development)\b",
        "learning growth development",
    ),
    (
        r"\b(?:beginning|starting|new hires?|first week|onboard\w*|oriented)\b",
        "onboarding buddy orientation",
    ),
    (r"\b(?:someone|who|help\w*)\b.{0,35}\b(?:new hires?|onboard\w*|oriented)\b", "buddy mentor"),
    (
        r"\b(?:leaving|i leave|resignation|quit|offboard\w*|departing)\b",
        "offboarding departing laptop return",
    ),
    (r"\b(?:buying|purchase|procurement)\b", "procurement purchase zip"),
    (r"\b(?:shipp\w*|postage|freight)\b", "shipping checkout delivery"),
    (r"\b(?:order minimum|minimum order|order threshold|set price)\b", "subtotal price checkbox"),
    (
        r"\b(?:appointments?|schedul(?:e[ds]?|ing)|reservations?|bookings?|time slots?)\b|"
        r"\bbook\s+(?:(?:a|an|the|my|their)\s+)?(?:sessions?|classes?|services?|time)\b",
        "book booking bookings schedule scheduling appointment appointments",
    ),
    (r"\b(?:download\w*|digital (?:product|item)s?)\b", "digital product products download"),
    (r"\b(?:online shop|storefront|online store|ecommerce)\b", "stores online ecommerce"),
    (r"\b(?:phishing|suspicious (?:email|message))\b", "phishing suspicious email report"),
    (r"\b(?:make|create|build) (?:a |my |our )?(?:site|website)\b", "site website editor"),
    (r"^(?:what (?:is|does)|tell me about) gitlab\b", "devops application lifecycle platform"),
    (r"^(?:what (?:is|does)|tell me about) wix\b", "website builder platform"),
    (r"\b(?:products|offerings|product families)\b", "product offerings features"),
)
_NOISE = frozenset(
    "a company gitlab wix works work help details information please know need tell person "
    "first let actually go really make someone contact special straight friday starts start "
    "file plan launch use gave should rules policy my next week cab clients do monday".split()
)
_CONDITION = re.compile(
    r"\b(?:and|if|unless|except|eligible|eligibility|compare|difference|versus|vs|both|"
    r"whereas|subject to|depends|contractors?|part.time|full.time)\b",
    re.I,
)
_SPLIT = re.compile(
    r"\?\s+|(?:\band\s+|,\s+)(?=(?:how|where|when|what|which|why|who|can|could|should|do|does|is|are)\b)",
    re.I,
)
_QUESTION_WORD = re.compile(
    r"\b(?:how|where|when|what|which|why|who|can|could|should|does)\b", re.I
)
_QUOTE_WHITESPACE = re.compile(r"[ \t\r\n\u00a0]+")
_SYSTEM_RECORD = re.compile(
    r"\b(?:how (?:much|many).{0,55}\b(?:do i have|have i|am i owed|left|remaining|did i)|"
    r"(?:check|what(?:'s| is)|show).{0,30}\bmy (?:pto |leave |vacation )?balance|"
    r"my (?:current |remaining |personal |actual )?(?:salary|pay|compensation|balance|"
    r"paystub|payslip|remaining (?:pto|leave))\b|"
    r"(?:status of my|my.{0,25}\bstatus)\s*(?:expense|reimbursement|claim|request)?|"
    r"(?:has|was|did|when will).{0,35}\bmy (?:expense|reimbursement|claim|leave request)"
    r".{0,30}\b(?:paid|approved|processed|arrive|reimbursed))\b",
    re.I,
)
_MERCHANT = re.compile(
    r"\b(?:set(?:ting)? up|add|configur\w*|offer|my store|our store|my customers|"
    r"seller|merchant|shipping rule|dashboard|store owner)\b",
    re.I,
)
_SHOPPER = re.compile(
    r"\b(?:buy|shopper|checkout|cart|get|qualify|receive|my order|shipping charge|"
    r"shipping cost|free for me|place an order|customer ordering)\b",
    re.I,
)
_SHIPPING = re.compile(r"\b(?:shipping|postage|freight|delivery)\b", re.I)
_OVERVIEW = re.compile(
    r"^\s*(?:(?:what (?:is|does)|tell me about) (?:gitlab|wix)(?: (?:do|make|sell|offer))?"
    r"|what (?:products|services|offerings) (?:does|do) (?:gitlab|wix) (?:sell|offer|provide))\s*[?.!]?\s*$",
    re.I,
)
_OVERVIEW_SOURCES = {
    "content/handbook/product/categories/gitlab-the-product/_index.md",
    "wix-platform-overview.md",
    "wix-product-families.md",
}
_BOOKING_CAPABILITY = re.compile(
    r"\b(?:pick|choose|select|reserve)\b.{0,20}\b(?:time slots?|a time)\b|"
    r"\b(?:accept|offer|take)\b.{0,20}\b(?:online )?bookings\b|"
    r"\b(?:let|allow|enable)\b.{0,28}\bbook\b.{0,20}\b(?:appointments?|sessions?|services?)\b",
    re.I,
)
_DIGITAL_SALES = re.compile(
    r"\bdigital (?:downloads?|products?|items?|files?)\b|"
    r"\b(?:sell|selling|offer|offering)\b.{0,45}\bdownload\w*\b",
    re.I,
)
_DIGITAL_EVIDENCE = re.compile(r"\b(?:digital|download\w*)\b", re.I)
_NARROW_FLIGHT = re.compile(
    r"\b(?:international|domestic|long.haul|short.haul|delegate|out.of.policy)\b", re.I
)
_SIGNPOST = re.compile(
    r"^(?:learn about|this page|in this (?:article|section)|click here|contents:)", re.I
)
_PRIVATE_QUALIFIER = re.compile(
    r"\b(?:email address|phone number|account number|social security|credential|"
    r"pass(?:word|phrase)|payment card|employee id|full name|date of birth)\b",
    re.I,
)
_NON_US = re.compile(
    r"\b(?:canada|canadian|united kingdom|u\.k\.|uk|england|germany|german|"
    r"france|french|australia|australian|india|indian|japan|japanese|netherlands|"
    r"belgium|ireland|singapore|korea|new zealand)\b",
    re.I,
)


@dataclass(frozen=True)
class Route:
    model: str
    thinking: str
    reason: str


@dataclass(frozen=True)
class Routing:
    routine_model: str = ROUTINE
    complex_model: str = COMPLEX
    routine_thinking: str = "MINIMAL"
    complex_thinking: str = "MEDIUM"
    routine_tokens: int = 4_000
    complex_tokens: int = 8_000

    def __post_init__(self):
        allowed = {ROUTINE: {"MINIMAL", "LOW", "MEDIUM", "HIGH"}, COMPLEX: {"MEDIUM", "HIGH"}}
        if (
            self.routine_thinking not in allowed.get(self.routine_model, ())
            or self.complex_thinking not in allowed.get(self.complex_model, ())
            or not 2_000 <= self.routine_tokens <= self.complex_tokens <= 12_000
        ):
            raise ValueError("Invalid Flash routing or evidence budget")


@dataclass(frozen=True)
class SynthesisInput:
    question: str = field(repr=False)
    evidence: tuple[dict, ...] = field(repr=False)
    route: Route
    intent: str
    applicability: str

    @property
    def model(self):
        return self.route.model

    def context(self):
        return {
            "question": self.question,
            "applicability": self.applicability,
            "intent": self.intent,
            "parts": _query_parts(self.question),
            "evidence": [
                {
                    **{key: value for key, value in row.items() if key != "excerpt"},
                    "segments": list(_applicable_segments(self.intent, self.question, row)),
                }
                for row in self.evidence
            ],
        }

    def gemini_payload(self):
        """Compile the planned Gemini request without network access or credentials."""
        from .portfolio_r2 import SAFETY_SETTINGS

        request = GenerationRequest(
            self.route.model,
            SYNTHESIS_INSTRUCTION,
            GenerationInput(self.question, None, ()),
            SYNTHESIS_OUTPUT_LIMIT,
        )
        return _request_payload(
            request,
            generation_model=self.route.model,
            selection_schema=SYNTHESIS_SCHEMA,
            safety_settings=SAFETY_SETTINGS,
            structured_context=self.context(),
            thinking_level=self.route.thinking,
            output_limit=SYNTHESIS_OUTPUT_LIMIT,
        )[1]


@dataclass(frozen=True)
class Profile:
    name: str
    database: Path
    sources: dict
    input_digest: str

    def eligible(self, row, applicability, intent):
        source = self.sources.get(row["document_id"])
        return (
            source is not None
            and source["version"] == row["version_id"]
            and (applicability == "us-employee" or source.get("scope") != "us-employee")
            and (applicability != "other-worker" or source.get("worker") != "employee")
            and (intent != "shopper" or source.get("intent") != "merchant")
            and (intent != "merchant" or source.get("intent") != "shopper")
            and (intent != "company-overview" or source["path"] in _OVERVIEW_SOURCES)
            and (intent != BENEFITS or source.get("category") == "rewards")
            and (intent != TEAM_PURCHASE or team_source(row, source))
        )


def index_input_digest(items):
    return digest(sorted((item.chunk_id, item.visibility, digest(item.text)) for item in items))


def _original_terms(value):
    return terms(value) - _NOISE


def _synonyms(question):
    groups = tuple(
        _original_terms(words) for pattern, words in _SYNONYMS if re.search(pattern, question, re.I)
    )
    if _BOOKING_CAPABILITY.search(question):
        return (
            *groups,
            _original_terms("booking bookings scheduling appointments services online"),
        )
    return groups


def _expanded_terms(question):
    return _original_terms(question).union(*_synonyms(question))


def _relevance(question, title, body):
    direct = _original_terms(question)
    groups = _synonyms(question)
    heading, text = _original_terms(title), _original_terms(body)
    expanded = direct.union(*groups)
    # Give concepts expressed in a heading and in its body more weight than
    # incidental mentions or many repeats of a single generic word.
    score = (
        4 * len(direct & heading)
        + 3 * len(direct & text)
        + sum(3 * min(2, len(group & heading)) + 2 * min(2, len(group & text)) for group in groups)
        + len(expanded & heading & text)
    )
    if _NARROW_FLIGHT.search(title) and not _NARROW_FLIGHT.search(question):
        score -= 12
    if re.search(_EQUIPMENT, question, re.I) and re.search(_REPAIR, question, re.I):
        score += 12 * bool(heading & {"repair", "repairs"})
    if re.search(_IT_SUPPORT, question, re.I) and _SUPPORT_DESTINATION.search(body):
        score += 12
    return score


def _supported(question, title, body):
    wanted = _original_terms(question)
    text = _original_terms(title + " " + body)
    direct = wanted & text
    groups = _synonyms(question)
    matches = sum(len(group & text) >= min(2, len(group)) for group in groups)
    if matches:
        return matches >= min(2, len(groups)) or len(direct) >= 2 or len(wanted) <= 2
    return bool(direct) and len(direct) >= (len(wanted) + 1) // 2


def _query_parts(question):
    parts = [part.strip(" ,?") for part in _SPLIT.split(question) if part.strip(" ,?")]
    if (
        len(parts) > 1
        and not _QUESTION_WORD.search(parts[0])
        and question.lstrip().startswith(parts[0] + ",")
    ):
        parts[:2] = [f"{parts[0]}, {parts[1]}"]
    return tuple(parts)


def _duration_support(wanted, body):
    for duration in _DURATION_VALUE.finditer(body):
        adjacent = body[max(0, duration.start() - 24) : duration.end() + 48]
        if len(wanted & _original_terms(adjacent)) >= min(2, len(wanted)):
            return True
    return False


def _rank_and_route(question, hits, profile, routing, *, hybrid=False, intent=""):
    parts = _query_parts(question)
    groups = []
    for part in parts:
        ranked = []
        topical = False
        overview = _OVERVIEW.fullmatch(part)
        booking = profile.name == WIX and _BOOKING_CAPABILITY.search(part)
        digital_sales = profile.name == WIX and _DIGITAL_SALES.search(part)
        it_support = profile.name == EMPLOYEE and re.search(_IT_SUPPORT, part, re.I)
        duration = _DURATION_REQUEST.search(part)
        filing = intent == PARENTAL_FILING and asks_filing(part)
        wanted = _original_terms(part)
        for row in hits:
            label = " ".join([row["title"], *row["section"]])
            body = row["excerpt"]
            source = profile.sources[row["document_id"]]
            semantic_rank = row.get("dense_rank")
            sparse_rank = row.get("sparse_rank")
            if overview and source["path"] not in _OVERVIEW_SOURCES:
                continue
            if digital_sales and not _DIGITAL_EVIDENCE.search(f"{label} {body}"):
                continue
            filing_step = filing and any(
                us_filing_step(row, segment["text"])
                for segment in _applicable_segments(intent, question, row)
            )
            lexical = bool(overview or filing_step or intent == TEAM_PURCHASE) or _supported(
                part, label, body
            )
            topical |= lexical
            # Independent retrieval ranks remain the main signal. Capped lexical
            # relevance can resolve nearby hits without discarding a paraphrase.
            score = min(30, max(0, _relevance(part, label, body))) / 15
            semantic = (
                score > 0
                and semantic_rank
                and semantic_rank <= 6
                and (not it_support or source.get("category") == "equipment-it")
            )
            named_section = (
                sparse_rank
                and sparse_rank <= 8
                and wanted & _original_terms(" ".join(row["section"]))
            )
            if not (lexical or (hybrid and (semantic or named_section))):
                continue
            if hybrid:
                score += 4 / (1 + semantic_rank / 4) if semantic_rank else 0
                score += 3 / (1 + sparse_rank / 4) if sparse_rank else 0
            if duration and _duration_support(wanted, body):
                score += 4
            if filing_step:
                score += 6
            if intent == TEAM_PURCHASE and team_intake(body):
                score += 4
            if booking and source["path"] == "wix-bookings-overview.md":
                score += 3
            if digital_sales and source["path"].endswith("-overview.md"):
                score += 2
            if it_support and source.get("category") == "equipment-it":
                score += 2
                if _SUPPORT_DESTINATION.search(body):
                    score += 2
                if not re.search(_EQUIPMENT, part, re.I) and source["path"].endswith(
                    _IT_SERVICE_ROOTS
                ):
                    score += 4
            ranked.append((score, row))
        ranked.sort(key=lambda item: (item[0], item[1]["score"]), reverse=True)
        groups.append([row for _, row in ranked] if topical else [])
    if not any(groups) or (
        not all(groups)
        and not (
            intent == PARENTAL_FILING
            and all(group or asks_filing(part) for part, group in zip(parts, groups, strict=True))
        )
    ):
        return [], None
    if len({group[0]["document_id"] for group in groups if group}) > 1:
        route = Route(
            routing.complex_model, routing.complex_thinking, "multiple supported subquestions"
        )
    elif _CONDITION.search(question) or len(parts) > 1:
        route = Route(
            routing.complex_model, routing.complex_thinking, "policy condition or comparison"
        )
    else:
        route = Route(routing.routine_model, routing.routine_thinking, "direct evidence lookup")
    return groups, route


def synthesis_passage(profile, row):
    source = profile.sources[row["document_id"]]
    return {
        "evidence_id": row["evidence_id"],
        "title": row["title"],
        "section": row["section"],
        "excerpt": row["excerpt"],
        "scope": source.get("scope", "public"),
        "worker": source.get("worker", "unspecified"),
        "policy_dates": source.get("policy_dates", []),
    }


def _applicable_segments(intent, question, row):
    return (
        segment
        for segment in source_segments(row["evidence_id"], row["excerpt"])
        if segment_applicable(intent, question, row, segment["text"])
    )


def applicable_passage(intent, question, row):
    return (
        intent not in {BENEFITS, PARENTAL_FILING, TEAM_PURCHASE}
        or next(_applicable_segments(intent, question, row), None) is not None
    )


def _evidence_context(question, groups, profile, route, routing, intent, applicability):
    complex_question = route.reason != "direct evidence lookup"
    budget = routing.complex_tokens if complex_question else routing.routine_tokens
    context, ids, seen = [], [], set()

    # Allocate each part's first passage before adding local context. For a
    # substantive anchor, adjacent steps and conditions can be more useful
    # than fresh hits from other sections with the same vocabulary.
    anchors = [group[0] for group in groups if group]
    coverage, companions, routing_passages = [], [], []
    for part, group in zip(_query_parts(question), groups, strict=True):
        if not group:
            continue
        anchor = group[0]
        anchor_text = " ".join([anchor["title"], *anchor["section"]])
        remaining = _original_terms(part) - _original_terms(anchor_text)
        it_routing = profile.name == EMPLOYEE and re.search(_IT_SUPPORT, part, re.I)
        if remaining:
            matching = [
                row for row in group[1:] if remaining & _original_terms(" ".join(row["section"]))
            ]
            if matching:
                coverage.append(
                    max(
                        matching,
                        key=lambda row: (
                            row["document_id"] == anchor["document_id"],
                            len(remaining & _original_terms(" ".join(row["section"]))),
                            -(row.get("sparse_rank") or 100),
                        ),
                    )
                )
        neighbors = anchor.get("neighbors", ())
        if _SIGNPOST.search(anchor["excerpt"].lstrip("*_- ")):
            children = [row for row in neighbors if row["section"][:-1] == anchor["section"]]
            if children:
                companions.extend(children[:1])
        for row in neighbors:
            label = " ".join([row["title"], *row["section"]])
            if it_routing and _SUPPORT_DESTINATION.search(row["excerpt"]):
                routing_passages.append(row)
            if (
                row["section"] == anchor["section"]
                or row["section"] == anchor["section"][:-1]
                or _supported(part, label, row["excerpt"])
            ):
                companions.append(row)
    additional = (
        row
        for group_rows in zip_longest(*(group[1:5] for group in groups))
        for row in group_rows
        if row is not None
    )
    for row in (*routing_passages, *anchors, *coverage, *companions, *additional):
        if len(context) >= (12 if complex_question else 5):
            break
        if (
            row["evidence_id"] in ids
            or not profile.eligible(row, applicability, intent)
            or not evidence_is_safe(row)
            or not applicable_passage(intent, question, row)
        ):
            continue
        excerpt = row["excerpt"]
        key = " ".join(excerpt.casefold().split())
        if any(key in previous or previous in key for previous in seen):
            continue
        passage = synthesis_passage(profile, row)
        envelope = SynthesisInput(question, (*context, passage), route, intent, applicability)
        encoded = canonical_json(envelope.gemini_payload())
        if token_reserve(encoded) <= budget and len(encoded.encode()) <= REQUEST_BYTES:
            ids.append(row["evidence_id"])
            context.append(passage)
            seen.add(key)
    return ids, tuple(context)


def _validated_draft(raw, excerpts):
    if not isinstance(raw, dict) or raw.keys() != {"outcome", "claims", "message"}:
        return (), "unverified_grounding", None
    outcome, drafts, message = (raw[key] for key in ("outcome", "claims", "message"))
    if type(outcome) is not str or type(drafts) is not list:
        return (), "unverified_grounding", None
    if (
        outcome == "clarified"
        and not drafts
        and type(message) is str
        and len(message) <= 300
        and not screen(message)
        and message.count("?") == 1
        and message.endswith("?")
        and not _PRIVATE_QUALIFIER.search(message)
    ):
        return (), "insufficient_evidence", message
    if outcome in {"insufficient", "conflict"} and not drafts:
        return (
            (),
            "conflicting_evidence" if outcome == "conflict" else "insufficient_evidence",
            None,
        )
    # Gemini may populate the clarification field even for an answer. Only
    # claim text can reach the answer, and every claim still needs exact support.
    if outcome != "answered" or not 1 <= len(drafts) <= 5:
        return (), "unverified_grounding", None
    normalized_excerpts = {
        key: _QUOTE_WHITESPACE.sub(" ", excerpt) for key, excerpt in excerpts.items()
    }
    claims = []
    for claim in drafts:
        if not isinstance(claim, dict) or claim.keys() != {"text", "support"}:
            return (), "unverified_grounding", None
        line, support = claim["text"], claim["support"]
        if type(line) is not str or not 1 <= len(line.strip()) <= 1000 or screen(line):
            return (), "unverified_grounding", None
        if type(support) is not list or not 1 <= len(support) <= 4:
            return (), "unverified_grounding", None
        citations = []
        for citation in support:
            if not isinstance(citation, dict) or citation.keys() != {"evidence_id", "quote"}:
                return (), "unverified_grounding", None
            evidence_id, quote = citation["evidence_id"], citation["quote"]
            if (
                type(evidence_id) is not str
                or type(quote) is not str
                or not 16 <= len(quote.strip()) <= 1200
                or _QUOTE_WHITESPACE.sub(" ", quote).strip(" ")
                not in normalized_excerpts.get(evidence_id, "")
            ):
                return (), "unverified_grounding", None
            citations.append(evidence_id)
        claims.append(Claim(line.strip(), tuple(dict.fromkeys(citations))))
    return tuple(claims), None, None


def offline_draft(request: SynthesisInput):
    """Deterministic passage preview. Semantic synthesis is exercised by recorded drafts."""
    claims = []
    for clause in _SPLIT.split(request.question):
        best = None
        for passage in request.evidence:
            title = passage["title"] + " " + " ".join(passage["section"])
            for quote in re.split(r"\n\s*\n", passage["excerpt"]):
                quote = quote.strip()
                if (
                    not 24 <= len(quote) <= 980
                    or screen(quote)
                    or (
                        request.intent != "company-overview"
                        and not _supported(clause, title, quote)
                    )
                ):
                    continue
                score = _relevance(clause, title, quote)
                if request.intent == "company-overview":
                    score += 10 * bool(
                        re.search(
                            r"\b(?:devops lifecycle|website builder|build websites)\b", quote, re.I
                        )
                    )
                    if re.search(r"\b(?:products?|services|offerings)\b", clause, re.I):
                        score += 12 * bool(re.search(r"\bproduct families\b", title, re.I))
                if _SIGNPOST.search(quote.lstrip("*_- ")):
                    score -= 12
                if best is None or score > best[0]:
                    best = score, quote, passage
        if best is None:
            return {"outcome": "insufficient", "claims": [], "message": ""}
        _, quote, passage = best
        line = re.sub(r"(?m)^[-*] +", "", quote)
        line = re.sub(r"\*\*([^*]+)\*\*|`([^`]+)`", lambda match: match[1] or match[2], line)
        if not any(claim["text"] == line for claim in claims):
            claims.append(
                {
                    "text": line,
                    "support": [{"evidence_id": passage["evidence_id"], "quote": quote}],
                }
            )
    return {"outcome": "answered", "claims": claims[:5], "message": ""}


@dataclass
class Answer:
    result: QueryResult
    message: str | None
    outcome: str
    details: dict


class KnowledgeEngine:
    """One query path for independent, explicitly local knowledge profiles."""

    def __init__(
        self, profiles, *, routing=Routing(), recording: Callable | None = None, hosted=None
    ):
        self.profiles = dict(profiles)
        if tuple(self.profiles) != (EMPLOYEE, WIX):
            raise ValueError("Employee and Wix profiles are required in display order")
        self.embedding = OfflineEmbedding()
        self.hosted = hosted
        self.routing = routing if hosted is None else hosted.grant.routing
        self.draft = offline_draft if recording is None else recording
        self.mode = "offline" if recording is None else "simulated"
        self._verified_builds = {}

    def execution_profile(self, name, browser):
        profile = self.profiles[name]
        if browser and self.hosted is not None and name in self.hosted.indexes:
            profile = replace(profile, database=self.hosted.indexes[name])
            return profile, self.hosted.embedding, self.hosted.mode
        return profile, self.embedding, self.mode

    def current_build(self, profile, store, embedding=None):
        embedding = self.embedding if embedding is None else embedding
        build = store.current_build(embedding)
        if self._verified_builds.get(profile.database) != build:
            if (
                index_input_digest(store.index_document_inputs()) != profile.input_digest
                or store.current_build(embedding) != build
            ):
                raise IndexUnavailable("Knowledge profile differs from its reviewed index")
            self._verified_builds[profile.database] = build
        return build

    def ready(self):
        if self.hosted is not None:
            self.hosted.check_active()
        for name in self.profiles:
            for browser in (False, True) if self.hosted is not None else (False,):
                profile, embedding, _ = self.execution_profile(name, browser)
                with VectorStore(profile.database, read_only=True) as store:
                    self.current_build(profile, store, embedding)

    def evidence(self, name, account, evidence_id, *, browser=False):
        profile, embedding, _ = self.execution_profile(name, browser)
        if embedding is not self.embedding:
            self.hosted.check_active()
        with VectorStore(profile.database, read_only=True) as store:
            build = self.current_build(profile, store, embedding)
            row = store.indexed_evidence(account, evidence_id)
            if (
                row is None
                or not profile.eligible(row, "us-employee", "")
                or not evidence_is_safe(row)
                or store.revalidate(account, build, (evidence_id,), check_firmware=False) != [row]
            ):
                return None
            if embedding is not self.embedding:
                self.hosted.check_active()
            return evidence_payload(row), profile.sources[row["document_id"]]

    def query(self, name, account, question, request_id, *, firmware=None, browser=None):
        started = monotonic()
        profile, embedding, mode = self.execution_profile(name, browser is not None)
        hosted = self.hosted if embedding is not self.embedding else None
        details = {
            "execution": mode,
            "embedding_model": None,
            "generation_model": None,
            "planned_model": None,
            "thinking_level": None,
            "routing_reason": None,
            "authorized_candidates": None,
            "passages_used": 0,
            "input_tokens": None,
            "output_tokens": None,
            "thinking_tokens": None,
            "estimated_cost_usd": None,
            "accounting": "No provider dispatch",
            "retrieval_ms": None,
            "generation_ms": None,
            "citation_integrity": "not applicable",
        }

        def finish(
            outcome, reason: AbstentionReason | None = None, message=None, claims=(), evidence=()
        ):
            if hosted is not None:
                hosted.check_active()
                hosted.details(details)
            details["total_ms"] = round((monotonic() - started) * 1000)
            event("knowledge_outcome", profile=name, result=outcome, **details)
            return Answer(
                QueryResult(
                    request_id, "answered" if claims else "abstained", claims, evidence, reason
                ),
                message,
                outcome,
                details,
            )

        intent = "company-overview" if _OVERVIEW.fullmatch(question) else ""
        if hosted is not None and name == EMPLOYEE:
            intent = policy_intent(question) or intent
        applicability = "us-employee" if name == EMPLOYEE else "public"
        with ExitStack() as stack:
            store = stack.enter_context(VectorStore(profile.database, read_only=True))
            build = self.current_build(profile, store, embedding)
            # This fixed demo account mapping is trusted server configuration.
            if account not in {"aster-operator", "aster-escalation"}:
                return finish("abstained", "insufficient_evidence")
            if (name == WIX and re.search(r"\bgitlab\b", question, re.I)) or (
                name == EMPLOYEE and re.search(r"\bwix\b", question, re.I)
            ):
                return finish("abstained", "insufficient_evidence")
            if name == EMPLOYEE and _SYSTEM_RECORD.search(question):
                return finish(
                    "abstained",
                    "insufficient_evidence",
                    "Check the relevant HR, payroll or expense system for your personal record. "
                    "You can ask here about the general policy or process.",
                )
            if (
                name == EMPLOYEE
                and re.search(r"\b(?:away|absence)\b.{0,40}\b(?:weeks?|days?)\b", question, re.I)
                and not re.search(r"\b(?:pto|vacation|sick|leave)\b", question, re.I)
            ):
                return finish(
                    "clarified",
                    "insufficient_evidence",
                    "Is this about planned vacation or PTO, sick time, or a formal leave of absence?",
                )
            if name == EMPLOYEE and (
                _NON_US.search(question) or re.search(r"\bcontractors?\b", question, re.I)
            ):
                applicability = "other-worker"
                if re.search(
                    r"\b(?:leave|pto|holiday|pay|benefit|insurance|retirement)\w*\b", question, re.I
                ):
                    return finish(
                        "abstained",
                        "insufficient_evidence",
                        "This snapshot covers US employees and global guidance. Check the policy for "
                        "your worker classification and location with your People team.",
                    )
            if name == WIX and _SHIPPING.search(question):
                if _MERCHANT.search(question):
                    intent = "merchant"
                elif _SHOPPER.search(question):
                    intent = "shopper"
                else:
                    return finish(
                        "clarified",
                        "insufficient_evidence",
                        "Are you setting shipping rules for a Wix store or checking shipping as a shopper?",
                    )

            def count(value):
                details["authorized_candidates"] = value

            retrieval_started = monotonic()
            search_terms = " ".join(sorted(_expanded_terms(question)))
            if intent == PARENTAL_FILING:
                search_terms += " initiate submit parental leave"
            if intent == TEAM_PURCHASE:
                search_terms += " zip procurement purchase software review"

            def eligible(row):
                return profile.eligible(row, applicability, intent) and applicable_passage(
                    intent, question, row
                )

            def unavailable():
                if intent == BENEFITS:
                    return finish("abstained", "insufficient_evidence", PLAN_LIMIT)
                if intent == TEAM_PURCHASE:
                    _, navigation = store.search_snapshot(
                        account,
                        question,
                        embedding,
                        strategy=RetrievalStrategy.SPARSE,
                        search_terms="zip procurement purchase request",
                        top_k=1,
                        eligible=lambda row: (
                            profile.eligible(row, applicability, intent)
                            and profile.sources[row["document_id"]]["path"].endswith(
                                "/procurement/_index.md"
                            )
                            and evidence_is_safe(row)
                        ),
                    )
                    current = store.revalidate(
                        account, build, tuple(row["evidence_id"] for row in navigation)
                    )
                    return finish(
                        "abstained",
                        "insufficient_evidence",
                        PURCHASE_LIMIT,
                        evidence=tuple(evidence_payload(row) for row in current),
                    )
                return finish("abstained", "insufficient_evidence")

            if hosted is not None:
                stack.enter_context(
                    hosted.browser_query(
                        profile,
                        account,
                        question,
                        firmware,
                        *browser,
                        build,
                        store,
                        intent,
                        applicability,
                    )
                )
                if intent == BENEFITS and plan_year(question) is None:
                    return finish(
                        "clarified",
                        "insufficient_evidence",
                        "Which benefits plan year should I look up?",
                    )
                # Establish local topical support before sending even a query embedding.
                _, local_hits = store.search_snapshot(
                    account,
                    question,
                    embedding,
                    top_k=28,
                    strategy=RetrievalStrategy.SPARSE,
                    search_terms=search_terms,
                    eligible=eligible,
                    on_candidates=count,
                )
                if not _rank_and_route(question, local_hits, profile, self.routing, intent=intent)[
                    0
                ]:
                    details["retrieval_ms"] = round((monotonic() - retrieval_started) * 1000)
                    return unavailable()
            with stage("knowledge_retrieval", profile=name):
                retrieved_build, hits = store.search_snapshot(
                    account,
                    question,
                    embedding,
                    firmware=firmware,
                    top_k=28,
                    strategy=RetrievalStrategy.RRF,
                    search_terms=search_terms,
                    eligible=eligible,
                    on_candidates=count,
                    include_neighbors=True,
                    include_hybrid_candidates=True,
                )
                groups, route = _rank_and_route(
                    question, hits, profile, self.routing, hybrid=True, intent=intent
                )
                ids, passages = (
                    _evidence_context(
                        question,
                        groups,
                        profile,
                        route,
                        self.routing,
                        intent,
                        applicability,
                    )
                    if route is not None
                    else ([], ())
                )
            if retrieved_build != build:
                raise IndexUnavailable("Knowledge index changed during retrieval")
            details["retrieval_ms"] = round((monotonic() - retrieval_started) * 1000)
            if details["authorized_candidates"] and hosted is None:
                details["embedding_model"] = embedding.profile.name
            if not passages:
                return unavailable()

            current = store.revalidate(account, build, tuple(ids), firmware=firmware)
            if any(
                not eligible(row)
                or not evidence_is_safe(row)
                or row["excerpt"] != passage["excerpt"]
                for row, passage in zip(current, passages, strict=True)
            ):
                raise IndexUnavailable("Knowledge evidence changed before generation")
            details.update(
                generation_model="EKA deterministic passages" if self.mode == "offline" else None,
                planned_model=route.model,
                thinking_level=route.thinking,
                routing_reason=route.reason,
                passages_used=len(passages),
            )
            generation_started = monotonic()
            with stage("knowledge_generation", profile=name, route=route.model):
                request = SynthesisInput(question, passages, route, intent, applicability)
                raw = self.draft(request) if hosted is None else hosted.generate(request)
            details["generation_ms"] = round((monotonic() - generation_started) * 1000)

            checked = store.revalidate(account, build, tuple(ids), firmware=firmware)
            if checked != current:
                raise IndexUnavailable("Knowledge evidence changed before response")
            if hosted is not None and (
                type(raw) is not dict
                or raw.get("outcome") not in ("clarified", "insufficient", "conflict")
            ):
                claims, reason, message = select_segments(
                    raw,
                    current,
                    len(_query_parts(question)),
                    offered_ids={
                        segment["id"]
                        for row in current
                        for segment in _applicable_segments(intent, question, row)
                    },
                )
            else:
                claims, reason, message = _validated_draft(
                    raw, {row["evidence_id"]: row["excerpt"] for row in current}
                )
            if reason == "unverified_grounding":
                details["citation_integrity"] = "failed"
            if claims:
                if intent == PARENTAL_FILING:
                    by_id = {row["evidence_id"]: row for row in current}
                    if not any(
                        us_filing_step(by_id[claim.evidence_ids[0]], claim.text) for claim in claims
                    ):
                        message = FILING_LIMIT
                if intent == TEAM_PURCHASE and not any(team_intake(claim.text) for claim in claims):
                    message = PURCHASE_LIMIT
                details["citation_integrity"] = "exact spans verified"
                used = {key for claim in claims for key in claim.evidence_ids}
                evidence = tuple(
                    evidence_payload(row) for row in current if row["evidence_id"] in used
                )
                outcome = "partial" if message else "answered"
                if intent == BENEFITS:
                    year_note = f"Benefits plan year {plan_year(question)}."
                    message = f"{year_note} {message}" if message else year_note
                return finish(
                    outcome,
                    message=message,
                    claims=claims,
                    evidence=evidence,
                )
            if (
                intent == TEAM_PURCHASE
                and reason in {"insufficient_evidence", "unverified_grounding"}
                and not message
            ):
                return unavailable()
            return finish("clarified" if message else "abstained", reason, message)
