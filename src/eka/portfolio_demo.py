"""The offline portfolio question guide and its reviewed evidence requirements."""

import json
from pathlib import Path

from .embeddings import OfflineEmbedding
from .retrieval import IndexUnavailable, VectorStore
from .sufficiency import compares_alternatives, select

CORPUS = Path(__file__).with_name("portfolio_data")
PORTFOLIO_TOP_K = 20


def execution_profile(embedding, model=None):
    return {
        "mode": "hosted" if model else "offline",
        "generation": model,
        "generation_provider": "Gemini Developer API" if model else None,
        "embedding": embedding.profile.name,
        "embedding_provider": "Gemini Developer API" if model else "EKA",
        "dimensions": embedding.profile.dimension,
        "store": "SQLite",
    }


def prepare_portfolio(database):
    with VectorStore(database) as store:
        generation = store.publish(CORPUS, expected_generation=store.generation)
        embedding = OfflineEmbedding()
        try:
            store.current_build(embedding)
        except IndexUnavailable:
            store.build_index(embedding, expected_generation=generation)


class PortfolioGuide:
    def __init__(self, root=CORPUS):
        self.scenarios = json.loads((root / "guide.json").read_text(encoding="utf-8"))


def generate_passages(request, rows, *, exact_identifiers=False, products=None):
    supported = (
        select(request.question, rows, exact_identifiers=exact_identifiers, products=products)
        if request.firmware is None
        else ()
    )
    return {
        "claims": [
            {"text": row["excerpt"], "evidence_ids": [row["evidence_id"]]} for row in supported
        ],
        "abstention_reason": None if supported else "insufficient_evidence",
        "finish_reason": "stop",
        "output_tokens": None,
    }


def verify_selected_passages(
    request,
    rows,
    draft,
    *,
    exact_identifiers=False,
    products=None,
    allow_supported_subset=False,
    allow_comparison_completion=False,
):
    """Keep an exact provider citation only if its cited set covers the question."""
    if not draft["claims"]:
        return draft
    cited = {key for claim in draft["claims"] for key in claim["evidence_ids"]}
    supported = select(
        request.question,
        [row for row in rows if row["evidence_id"] in cited],
        exact_identifiers=exact_identifiers,
        products=products,
    )
    verified = {row["evidence_id"] for row in supported}
    if verified and verified == cited:
        return draft
    if verified and allow_supported_subset:
        claims = [claim for claim in draft["claims"] if set(claim["evidence_ids"]) <= verified]
        if {key for claim in claims for key in claim["evidence_ids"]} == verified:
            return {**draft, "claims": claims}
    if (
        allow_comparison_completion
        and not verified
        and len(rows) == 2
        and compares_alternatives(request.question)
    ):
        alternatives = select(
            request.question, rows, exact_identifiers=exact_identifiers, products=products
        )
        paired = {row["evidence_id"] for row in alternatives}
        if len(paired) == 2 and cited and cited < paired:
            return {
                **draft,
                "claims": [
                    {"text": row["excerpt"], "evidence_ids": [row["evidence_id"]]}
                    for row in alternatives
                ],
            }
    return {**draft, "claims": [], "abstention_reason": "unverified_grounding"}
