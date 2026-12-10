"""Local ranking of current, authorized evidence for the retrieval experiment."""

import re
from collections import Counter

from .retrieval import _keywords

_DEVICE_RANK_ADJUSTMENT = 8
_MIN_DEVICE_DOCUMENTS = 2
_CLAUSE_POOL = 12
_CLAUSE_BREAK = re.compile(r"\band\b|;", re.IGNORECASE)
_FUNCTION_WORDS = frozenset(
    "a an are can could do does for has have how i is it of on or should that the "
    "there to used was what when where which who will with would".split()
)


def _title_prefix(hit):
    terms = _keywords(hit["title"])
    return terms[0] if terms else ""


def device_rank(question, pool):
    """Use repeated catalog title prefixes as a soft device signal."""
    prefixes = Counter(
        prefix for _, prefix in {(hit["document_id"], _title_prefix(hit)) for hit in pool}
    )
    devices = {
        prefix
        for prefix, count in prefixes.items()
        if count >= _MIN_DEVICE_DOCUMENTS and prefix and prefix not in _FUNCTION_WORDS
    }
    mentioned = devices.intersection(_keywords(question))
    if len(mentioned) != 1:
        return pool, devices
    target = mentioned.pop()

    def adjusted(item):
        rank, hit = item
        prefix = _title_prefix(hit)
        if prefix == target:
            return rank - _DEVICE_RANK_ADJUSTMENT
        if prefix in devices:
            return rank + _DEVICE_RANK_ADJUSTMENT
        return rank

    return [hit for _, hit in sorted(enumerate(pool), key=adjusted)], devices


def multipart_rank(question, pool, device_terms, *, top_k):
    """Reserve a candidate for each nonduplicate clause with lexical support."""
    clauses = list(
        dict.fromkeys(
            frozenset(_keywords(part)) - _FUNCTION_WORDS - device_terms
            for part in _CLAUSE_BREAK.split(question, maxsplit=top_k - 1)
        )
    )
    clauses = [clause for clause in clauses if clause]
    if len(clauses) < 2:
        return pool
    shortlist = pool[:_CLAUSE_POOL]
    words = [set(_keywords(" ".join((hit["title"], hit["excerpt"])))) for hit in shortlist]
    chosen = []
    documents = set()
    for clause in clauses:
        remaining = [i for i, terms in enumerate(words) if i not in chosen and clause & terms]
        if remaining:
            slot = max(
                remaining,
                key=lambda i: (
                    len(clause & words[i]),
                    shortlist[i]["document_id"] not in documents,
                ),
            )
            chosen.append(slot)
            documents.add(shortlist[slot]["document_id"])
    return [pool[i] for i in chosen] + [hit for i, hit in enumerate(pool) if i not in chosen]
