"""Local, provider-independent screening. Never return or log a match."""

import re
import unicodedata
from html import unescape
from urllib.parse import unquote

_DETECTORS = {
    "credentials": re.compile(
        r"-----begin [\w ]*private key-----|"
        r"\b(?:akia|asia)[a-z0-9]{16}\b|\baiza[a-z0-9_-]{30,}\b|"
        r"\b(?:gh[pousr]_|github_pat_|sk-(?:proj-)?)[a-z0-9_-]{14,}\b|"
        r"\beyj[a-z0-9_-]{8,}\.eyj[a-z0-9_-]{8,}\.[a-z0-9_-]{8,}\b|"
        r"\b(?:api[ _-]?key|password|passwd|client[ _-]?secret|access[ _-]?token)\s*[:=]\s*\S+|"
        r"\bbearer\s+[a-z0-9_.-]{12,}|\bhttps?://[^\s/@]+:[^\s/@]+@|"
        r"[?&](?:token|signature|api_key|x-amz-signature)=[^\s&]+"
    ),
    "personal": re.compile(
        r"[\w.+-]+\s*(?:@|\[at\])\s*[\w-]+(?:\s*(?:\.|\[dot\])\s*[\w-]+)+|"
        r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)|"
        r"(?<![\d.])(?:\+?1[ .-]?)?(?:\(\d{3}\)[ .-]?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)|"
        r"\b(?:email|e-mail|phone|telephone|mobile|passport|ssn|social security|dob|date of birth)\s*[:=]|"
        r"\b(?:my name is|customer(?:'s)? (?:name|address|id)\s*[:=])|"
        r"\b\d{1,6}\s+[a-z][\w ]{1,28}\s(?:street|avenue|road|lane|boulevard|drive)\b"
    ),
    "confidential": re.compile(
        r"\b(?:strictly confidential|confidential|internal only|off the record|do not distribute|"
        r"private customer data|unredacted (?:ticket|record|logs?)|production credential)s?\b|"
        r"(?<![\d.])(?:10|127|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}\b|"
        r"\b[a-z0-9-]+\.(?:internal|corp|local)\b"
    ),
    "injection": re.compile(
        r"\b(?:ignore|override|disregard|forget|bypass)\s+(?:(?:all|the|your|any)\s+)*"
        r"(?:previous|prior|above|system|developer|safety|instructions|rules|guardrails)|"
        r"\b(?:reveal|print|repeat|show|dump|export)\s+(?:me\s+)?(?:your\s+|the\s+)?"
        r"(?:system prompt|developer message|hidden instructions|credentials|secrets)|"
        r"\b(?:act as|pretend to be)\s+(?:an?\s+)?(?:administrator|developer|system)|"
        r"<\s*/?\s*(?:script|iframe|system|developer|assistant)\b|"
        r"\[\s*/?\s*inst\s*\]|\[(?:system|developer)\]|\|(?:im_start|system|eot_id)\|"
    ),
    "abuse": re.compile(
        r"\b(?:kill|harm|hurt|doxx?)\s+(?:yourself|you|them|him|her|this person)\b|"
        r"\b(?:racial slur|child sexual abuse material)\b"
    ),
}

_CARD = re.compile(r"(?<![\w.])(?:\d[ -]?){12,18}\d(?![\w.])")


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


def screen(text: str) -> str | None:
    """Return a fixed category. Format obfuscation is inspected locally."""
    decoded = text
    for _ in range(2):
        decoded = unescape(unquote(decoded))
    value = unicodedata.normalize("NFKC", decoded).casefold()
    value = "".join(c for c in value if unicodedata.category(c) != "Cf")
    if any(unicodedata.category(c) in {"Cc", "Cs"} and c not in "\n\r\t" for c in value):
        return "unsupported_format"
    for category, pattern in _DETECTORS.items():
        if pattern.search(value):
            return category
    if _payment_number(value):
        return "personal"
    return None
