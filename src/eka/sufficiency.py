"""Conservative extractive coverage over authorized passages."""

import re
from dataclasses import dataclass

_ALIASES = (
    (r"\bname[- ]?servers?\b|\bnameservers?\b", "nameserver"),
    (r"\bpoint(?:ed|ing|s)?\b", "pointing"),
    (r"\bold site\b|\bformer site\b|\bprevious (?:site|website)\b|\bold page\b", "oldsite"),
    (r"\b(?:manag\w+|controls?|hosts?|hosting) (?:my |the |your |its |our )?dns\b", "manage dns"),
    (
        r"\b(?:company|provider) (?:i|we|you) (?:bought|registered) (?:the|my|our|your) domain (?:from|with)\b",
        "registrar",
    ),
    (r"\b(?:stored|located|move[ds]?)\b", "location"),
    (r"\b(?:indexing|indexed|index|text-index)\b", "index"),
    (r"\b(?:hyphenated|hyphens?|dashes?)\b", "hyphen"),
    (r"\b(?:diagnosti\w*|diagnos\w*)\b", "diagnostic"),
    (r"\b(?:preflight|prerequisites?)\b", "preflight"),
    (r"\b(?:assur\w*|guarante\w*|sla|promis\w*)\b", "guarantee"),
    (r"\b(?:losing availability|zero[- ]downtime|outage|downtime)\b", "downtime"),
    (r"\b(?:logs?|logging)\b", "log"),
    (r"\b(?:restart|reboot)(?:ed|ing|s)?\b", "restart"),
    (r"\bissu(?:e|es|ed|ing)\b", "issue"),
    (r"\b(?:provid(?:e|es|ed)|provisions?|includes?)\b", "provide"),
    (r"\bsearch(?:es|ed|ing)?\b", "search"),
    (r"\btransfer(?:s|red|ring)?\b", "transfer"),
    (r"\b(?:locate|find|identify|identify which)\b", "identify"),
    (r"\b(?:failed|failing|failure|fails?|errors?)\b", "failure"),
    (r"\b(?:escalation|escalate|escalated|escalating)\b", "escalation"),
    (r"\b(?:send|route|routing|forward)\b", "route"),
)
_STOP = frozenset(
    """a an and are as at be but by can could did do does for from had has have how i if in into is
    it its me much must my of on or our she should so some than that the their them then there
    these they this those to use using was were what when where which while who why will with would
    you your please still instead see either after before during just what get make show was""".split()
)
_PRODUCTS = frozenset("wix atlas ibm oracle cloudflare datapower itcam mysql jazzsm dash".split())
_ANCHORS = frozenset(
    "cname proxy transfer hyphen log preflight oldsite escalation guarantee nameserver pointing retry automatic certificate downtime billing login password".split()
)
_RELATIONS = {
    "guarantee": r"\bguarantee\b",
    "management": r"\b(?:manag\w*|responsib\w*|administer\w*)\b",
    "registration": r"\b(?:regist(?:ered|ration)|registrar)\b",
    "timing": r"\b(?:after|before|during|until|within|hours?|minutes?|days?|wait)\b",
    "cost": r"\b(?:cost|pric\w*|fee|free|charg\w*)\b",
    "restore": r"\b(?:restor\w*|recover\w*|re-enabl\w*|reinstat\w*)\b",
    "location": r"\b(?:location|directory|file|stored|path|tray|queue|slot|\.properties)\b",
    "color": r"\b(?:colou?r|label(?:ed|led))\b.{0,30}\b(?:blue|red|green|black|white|yellow|orange|purple)\b",
    "verify": r"\b(?:look up|compare|verify|validate|lookup)\b",
    "provide": r"\bprovide\b",
}
_SPLIT = re.compile(
    r"(?:\band\s+(?=(?:how|when|who|where|why|what|does|will|escape|verify|search|identify|configure|enable|disable|restore|reset|remove|delete)\b)|\binstead of\b|\bversus\b|\bvs\.?\s+|(?<=\?)\s+)"
)
_OPERATIONAL_ID = re.compile(r"[a-z][a-z0-9_]+(?:[-_][a-z0-9]+)*[-_]\d[a-z0-9]*\Z")


def normalized(value):
    value = value.casefold().replace("’", "'")
    for pattern, replacement in _ALIASES:
        value = re.sub(pattern, replacement, value)
    return value


def terms(value):
    return frozenset(re.findall(r"[a-z][a-z0-9_-]+|\d+(?:\.\d+)+", normalized(value))) - _STOP


@dataclass(frozen=True)
class Requirement:
    terms: frozenset[str]
    products: frozenset[str]
    relation: str | None
    qualifier: frozenset[str]
    quantity: tuple[str, ...]


def requirements(question):
    normalized_question = normalized(question)
    comparison = re.search(r"\b(?:instead of|versus|vs\.?)\b", normalized_question)
    clauses = [clause.strip(" ,?") for clause in _SPLIT.split(normalized_question)]
    products = terms(clauses[0]) & _PRODUCTS
    result = []
    for clause in filter(None, clauses):
        words = terms(clause)
        relation = next(
            (
                name
                for name, trigger in (
                    ("guarantee", r"\bguarantee\b"),
                    (
                        "registration",
                        r"\b(?:registrar|domain registration)\b.*\b(?:change|stay|remain)\b|\b(?:keep|change|switch)\b.*\bregistrar\b",
                    ),
                    (
                        "management",
                        r"\b(?:who|which (?:company|organization|provider))\b.*\bmanage\b",
                    ),
                    ("timing", r"^when\b"),
                    ("cost", r"\b(?:cost|price|free|fee)\b"),
                    ("restore", r"\b(?:restore|re-enable|recover)\b"),
                    ("location", r"\bwhere\b.*\b(?:log|location|load|route)\b"),
                    ("color", r"\bwhat colou?r\b"),
                    ("verify", r"\b(?:how.*check|verify|validate)\b.*\brecords?\b"),
                    ("provide", r"\bdoes\b.*\bprovide\b"),
                )
                if re.search(trigger, clause)
            ),
            None,
        )
        if relation is None and comparison and result:
            relation = result[0].relation
        conditions = re.search(r"\b(?:without|except|unless|while) (.+)$", clause)
        qualifier = terms(conditions[1]) if conditions else frozenset()
        quantity = tuple(
            re.findall(r"\b\d+(?:\.\d+)?\s+(?:hours?|days?|minutes?|seconds?|years?)\b", clause)
        )
        result.append(
            Requirement(
                words - _PRODUCTS, words & _PRODUCTS or products, relation, qualifier, quantity
            )
        )
    return tuple(result)


def supports(requirement, passage, label, *, exact_identifiers=False):
    searchable = terms(f"{label} {passage}")
    word_matches = requirement.terms & searchable
    required_versions = {term for term in requirement.terms if term[0].isdigit()}
    if exact_identifiers:
        required_versions |= {term for term in requirement.terms if _OPERATIONAL_ID.fullmatch(term)}
    if not (required_versions | (requirement.terms & _ANCHORS)) <= searchable:
        return 0
    if requirement.products and not requirement.products <= searchable:
        return 0
    if any(quantity not in normalized(passage) for quantity in requirement.quantity):
        return 0
    if requirement.qualifier and not (
        requirement.qualifier <= terms(passage)
        and re.search(r"\b(?:without|except|unless|while)\b", passage, re.I)
    ):
        return 0
    if requirement.relation and not re.search(
        _RELATIONS[requirement.relation], normalized(passage)
    ):
        return 0
    minimum = 1 if requirement.relation and len(requirement.terms) <= 2 else 2
    if len(word_matches) < minimum:
        return 0
    return len(word_matches)


def select(question, rows, *, exact_identifiers=False):
    """Return one authorized passage per material clause, or abstain."""
    needed = requirements(question)
    if not needed or len(needed) > 5:
        return ()
    answers = []
    for requirement in needed:
        matches = [
            (
                supports(
                    requirement,
                    row["excerpt"],
                    " ".join(
                        (
                            row["title"],
                            *row["section"],
                            row.get("document_id", "").replace("-", " "),
                        )
                    ),
                    exact_identifiers=exact_identifiers,
                ),
                row,
            )
            for row in rows
        ]
        score, row = max(matches, key=lambda match: match[0], default=(0, None))
        if not score:
            return ()
        if row not in answers:
            answers.append(row)
    return tuple(answers)
