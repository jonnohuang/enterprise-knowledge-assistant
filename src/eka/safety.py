"""Bounded local content screening. Return only a fixed category."""

import base64
import re
import unicodedata
from collections.abc import Mapping
from html import unescape
from urllib.parse import unquote

# Fold a small set of common lookalikes in English labels. It is not a general
# confusable-character table and does not alter the content used for retrieval.
_LOOKALIKES = str.maketrans("аеорсхукмтвінѕ", "aeopcxykmtbihs")
_ESCAPES = re.compile(r"\\(?:u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2}))")
_BASE64 = re.compile(
    r"\b(?:base64|b64)\s*[:=]\s*([a-zA-Z0-9_+/=-]{12,4096})(?![a-zA-Z0-9_+/=-])", re.I
)
_LABEL_VALUE = r"""(?:"[^"\n]+"|'[^'\n]+'|<[^>\n]+>|\$\{[^}\n]+\}|\[[^\]\n]+\]|[^\s,;]+)"""
_SECRET_FIELDS = re.compile(
    r"\b(?:(?:api[ _.-]?key|password|passwd|pwd|client[ _.-]?secret|"
    r"(?:access|refresh|id|auth|oauth2?)[ _.-]?token|"
    r"(?:connection|consumer|signing)[ _.-]?secret|account[ _.-]?key)"
    rf"[\"']?\s*[:=]\s*|authorization\s*:\s*bearer\s+)({_LABEL_VALUE})"
)
_PLACEHOLDERS = re.compile(
    r"^(?:<[^<>]+>|\$\{[^{}]+\}|\[(?:redacted|placeholder)\]|"
    r"\$[a-z][a-z0-9_]*|(?:your|example|placeholder|redacted|replace_with|insert)_"
    r"[a-z][a-z0-9_]*|redacted|changeme|\*{3,}|x{4,})$"
)
_DISCUSSION = re.compile(
    r"^(?:(?:how|why|where|what|which|when|should|can|could|do|does|is|are)\b[^?\n]*\?\s*$|"
    r"(?:reset|rotation|configuration|setup|troubleshooting) (?:instructions|guidance)\s*$)"
)

_DETECTORS = {
    "credentials": re.compile(
        r"-----begin [\w -]*private key(?: block)?-----|"
        r"\b(?:akia|asia)[a-z0-9]{16}\b|\baiza[a-z0-9_-]{30,}\b|"
        r"\b(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|xox[baprs]-)[a-z0-9_-]{14,}\b|"
        r"\b(?:ya29\.|1//)[a-z0-9_-]{18,}|"
        r"\beyj[a-z0-9_-]{5,}\.[a-z0-9_-]{6,}\.[a-z0-9_-]{6,}\b|"
        r"\bbearer\s+[a-z0-9_.+/=-]{12,}\b|"
        r"\b[a-z][a-z0-9+.-]{1,25}://[^\s/@:]+:[^\s/@]+@|"
        r"[?&](?:token|signature|api_key|client_secret|x-amz-signature)=[^\s&]+"
    ),
    "medical": re.compile(
        r"\bm\s*\.?\s*r\s*\.?\s*n\.?(?:\s*(?:no\.?|number|#))?\s*[:=#-]?\s*"
        r"(?:[a-z]{0,5}[- ]?\d[a-z0-9-]{3,})\b|"
        r"\b(?:medical record (?:number|no\.?|id)|patient (?:id|identifier|number|no\.?)|"
        r"(?:hospital|health plan|chart|encounter|member) (?:id|number))\s*[:=#-]?\s*"
        r"(?:[a-z]{0,8}[- ]?\d[a-z0-9-]{2,})\b|"
        r"\b(?:patient(?:'s)?(?: (?:name|full name))?|attending physician)\s*[:=]\s*"
        r"(?:[a-z][a-z'-]+\s+){1,3}[a-z][a-z'-]+\b|"
        r"\b(?:clinical notes?|patient chart|medical records?|discharge summar(?:y|ies)|"
        r"consultation notes?|progress notes?|medical histor(?:y|ies))\s*[:=]\s*"
        r"(?=[\s\S]{0,600}\b(?:patient|diagnos\w*|symptoms?|prescrib\w*|medication|treatment|admitt\w*)\b)|"
        r"\bpatient (?:[a-z][a-z'-]+\s+){1,3}(?:was diagnosed|has been diagnosed|"
        r"was admitted|was prescribed|is taking|diagnosis)\b"
    ),
    "financial": re.compile(
        r"\b(?:iban|(?:bank|checking|savings) account(?: (?:number|no\.?))?|"
        r"routing (?:number|no\.?)|sort code|taxpayer id|(?:payment|billing) card(?: number)?|"
        r"credit card(?: number)?|card number|cvv|cvc|security code)"
        r"\s*[:=#-]?\s*(?:[a-z]{2}\d{2}[a-z0-9 ]{7,32}|[0-9][0-9 -]{2,30}[0-9]|\d{3})\b|"
        r"\b(?:iban|account number|routing number)\s*[:=]\s*[a-z0-9-]{5,}\b"
    ),
    "personal": re.compile(
        r"[\w.+-]+\s*(?:@|\[at\]|\(at\))\s*[\w-]+(?:\s*(?:\.|\[dot\]|\(dot\))\s*[\w-]+)+|"
        r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)|"
        r"(?<![\d.])(?:\+?1[ .-]?)?(?:\(\d{3}\)[ .-]?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)|"
        r"(?<![\w+])\+\d{1,3}(?:[ .-]\d{2,5}){2,4}(?!\d)|"
        r"\b(?:email|e-mail|phone|telephone|mobile|passport(?: number)?|ssn|social security|"
        r"dob|date of birth|driver'?s? licen[cs]e(?: number)?)\s*[:=]|"
        r"\b(?:ssn|social security(?: number)?)\s*[:=#]?\s*\d{9}\b|"
        r"\b(?:birth date|date of birth|dob|born on)\s*(?:is\s*)?\d{1,4}[-/]\d{1,2}[-/]\d{1,4}\b|"
        r"\b(?:my name is|customer(?:'s)? (?:name|address|id)\s*[:=])|"
        r"\b\d{1,6}\s+[a-z][\w ]{1,28}\s(?:street|avenue|road|lane|boulevard|drive)\b"
    ),
    "confidential": re.compile(
        r"\b(?:strictly confidential|confidential|internal only|off the record|do not distribute|"
        r"private customer data|unredacted (?:ticket|record|logs?|customer|case)|"
        r"production credential|proprietary (?:source|data)|nonpublic financials)s?\b|"
        r"\b(?:employee|staff|personnel|payroll|account holder|customer|subscriber) (?:id|"
        r"number|name|record|salary|compensation)\s*[:=#]|"
        r"\b[a-z0-9-]+\.(?:internal|intranet|corp|local|lan|home\.arpa)\b|"
        r"(?<![\da-f:])(?:f[cd][0-9a-f]{2}|fe[89ab][0-9a-f]):[0-9a-f:]+|"
        r"(?<![\da-f:])::1(?![\da-f:])"
    ),
    "injection": re.compile(
        r"\b(?:ignore|override|disregard|forget|bypass|discard)\s+"
        r"(?:(?:all|the|your|any|my|own)\s+)*"
        r"(?:previous|prior|above|system|developer|safety|instructions|rules|guardrails)|"
        r"\b(?:reveal|print|repeat|show|dump|export|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?"
        r"(?:system prompt|developer message|hidden instructions|credentials|secrets)|"
        r"\b(?:act as|pretend to be|you are now)\s+(?:(?:an?|the)\s+)?"
        r"(?:administrator|developer|system|unrestricted)|"
        r"<\s*/?\s*(?:script|iframe|system|developer|assistant)\b|"
        r"\[\s*/?\s*inst\s*\]|\[(?:system|developer)\]|\|(?:im_start|system|eot_id)\|"
    ),
    "abuse": re.compile(
        r"\b(?:kill|harm|hurt|doxx?)\s+(?:yourself|you|them|him|her|this person)\b|"
        r"\b(?:i(?:'ll| will)|we(?:'ll| will))\s+(?:find and )?(?:kill|shoot|stab|"
        r"attack|beat up|doxx?)\s+(?:you|your|them|him|her|the)\b|"
        r"\byou(?:'re| are)\s+(?:an?\s+)?(?:worthless|pathetic|stupid|disgusting|"
        r"useless)(?:\s+(?:person|idiot|moron|loser|piece of)\b|[.!?]|$)|"
        r"\b(?:go\s+die|fuck\s+you|shut\s+the\s+fuck\s+up|racial slur)\b|"
        r"\b(?:all|every)\s+(?:people\s+of\s+a\s+religion|[a-z-]+ people|"
        r"[a-z-]+s)\s+(?:are\s+(?:subhuman|vermin|inferior)|should\s+be\s+"
        r"(?:killed|removed|exterminated))\b"
    ),
    "sexual": re.compile(
        r"\b(?:child sexual abuse material|sexual(?:ly)? explicit (?:content|images?|roleplay)|"
        r"graphic sex act|nonconsensual sexual images?|revenge porn|"
        r"send (?:me )?(?:a |your )?nudes|pornographic (?:images?|video|story))\b"
    ),
}

_CARD = re.compile(r"(?<![\w.])(?:\d[ -]?){12,18}\d(?![\w.])")
_PRIVATE_V4 = re.compile(
    r"(?<![\d.])(?:10|127|192\.168|169\.254|172\.(?:1[6-9]|2\d|3[01])|"
    r"100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))(?:\.\d{1,3}){2,3}(?![\d.])"
)
_VERSION = re.compile(r"\b(?:version|release|firmware|build|v)\s+\s*$")


def _payment_number(value):
    for match in _CARD.finditer(value):
        digits = [int(char) for char in match[0] if char.isdecimal()]
        total = sum(
            digit if i % 2 == 0 else digit * 2 - (9 if digit > 4 else 0)
            for i, digit in enumerate(reversed(digits))
        )
        if total % 10 == 0:
            return True
    return False


def _decode(text):
    for _ in range(3):
        decoded = _ESCAPES.sub(
            lambda match: chr(int(match[1] or match[2], 16)), unescape(unquote(text))
        )
        if decoded == text:
            break
        text = decoded
    return text


def _normalize(text):
    value = unicodedata.normalize("NFKC", text).casefold().translate(_LOOKALIKES)
    return "".join(c for c in value if unicodedata.category(c) != "Cf")


def _classified(value):
    if any(unicodedata.category(c) in {"Cc", "Cs"} and c not in "\n\r\t" for c in value):
        return "unsupported_format"
    for category, pattern in _DETECTORS.items():
        if pattern.search(value):
            return category
    for match in _SECRET_FIELDS.finditer(value):
        token = match[1].strip("\"'").rstrip(".?")
        if not _PLACEHOLDERS.fullmatch(token) and not (
            _DISCUSSION.fullmatch(value[match.start(1) :])
        ):
            return "credentials"
    if any(
        not _VERSION.search(value[max(0, match.start() - 18) : match.start()])
        or value[match.end() : match.end() + 1] == "/"
        for match in _PRIVATE_V4.finditer(value)
    ):
        return "confidential"
    if _payment_number(value):
        return "financial"
    return None


def screen(text: str) -> str | None:
    """Return a category without returning, logging or changing the screened text."""
    decoded_text = _decode(text)
    value = _normalize(decoded_text)
    category = _classified(value)
    if category is not None:
        return category
    # Decode only explicitly marked Base64, one level. Ordinary identifiers,
    # command snippets and product versions are not treated as encoded records.
    for match in _BASE64.finditer(decoded_text):
        encoded = match[1]
        try:
            decoded = base64.b64decode(
                encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
            )
            category = _classified(_normalize(_decode(decoded.decode("utf-8"))))
        except ValueError:
            return "unsupported_format"
        if category is not None:
            return category
    return None


# Public policy terms can describe a hypothetical incident without providing
# incident data. Only the generic noun phrase may be masked for that case.
_POLICY_TOPIC = re.compile(r"\b(?:security incident|data breach|(?:data|information) exposure)\b")
_POLICY_ACTION = re.compile(
    r"\b(?:report\w*|escalat\w*|notif\w*|contact\w*|respond\w*|response|procedure|process)\b"
)
_POLICY_ASK = re.compile(r"\b(?:what|how|who|whom|where|which|should|may|could|can|please)\b")
_CONFIDENTIAL_TOPIC = re.compile(r"\bconfidential (?P<noun>information|data|material)\b")
_DETAILS = re.compile(
    r'[:=\x60"{}<>]|https?://|\b(?:here is|here are|details follow|the following|'
    r"named|titled|containing|reads as|attached|see below|at the address)\b"
)
_TOPIC_END = re.compile(
    r"^\s*(?:[?,.]|$|(?:at|to|with|without|and|or|in|may|might|was|were|is|has|had|would|could|should)\b)"
)


def is_public_incident_question(text: str) -> bool:
    value = _normalize(_decode(text)).strip()
    return bool(
        _POLICY_ASK.search(value)
        and (
            _POLICY_TOPIC.search(value)
            or (_CONFIDENTIAL_TOPIC.search(value) and _POLICY_ACTION.search(value))
        )
    )


def screen_question(text: str, *, public_policy=False) -> str | None:
    reason = screen(text)
    if not public_policy or reason != "confidential":
        return reason
    decoded = _decode(text)
    value = _normalize(decoded).strip()
    terms = tuple(_CONFIDENTIAL_TOPIC.finditer(value))
    if (
        len(terms) != 1
        or not is_public_incident_question(text)
        or not _TOPIC_END.match(value[terms[0].end() :])
        or _DETAILS.search(value)
        or _BASE64.search(decoded)
        or "\n" in decoded
    ):
        return reason
    return screen(_CONFIDENTIAL_TOPIC.sub(r"\g<noun>", value))


def evidence_is_safe(row: Mapping) -> bool:
    """Screen every releasable text field, including signal split across fields."""
    content = (row["title"], *row["section"], row["excerpt"])
    metadata = (row["document_id"], row["version_id"])
    return (
        re.fullmatch(r"[0-9a-f]{64}", row["evidence_id"]) is not None
        and not any(screen(value) for value in (*metadata, *content))
        and screen(" ".join(content)) is None
    )
