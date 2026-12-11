"""The offline portfolio question guide and its reviewed evidence requirements."""

import json
from hashlib import sha256
from pathlib import Path

from .embeddings import OfflineEmbedding
from .retrieval import IndexUnavailable, VectorStore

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
        scenarios = json.loads((root / "guide.json").read_text(encoding="utf-8"))
        self._sources = {}
        self.scenarios = []
        for scenario in scenarios:
            questions = []
            for case in scenario["questions"]:
                key = self._key(case["question"])
                if key in self._sources:
                    raise ValueError("Duplicate portfolio question")
                self._sources[key] = [tuple(source) for source in case["sources"]]
                questions.append({k: v for k, v in case.items() if k != "sources"})
            self.scenarios.append({**scenario, "questions": questions})

    @staticmethod
    def _key(question):
        return " ".join(question.casefold().rstrip("?").split())

    def generate(self, request, rows):
        # Keys and digests are reviewed fixtures. Only current authorized retrieval
        # rows can supply claim text or evidence IDs.
        required = self._sources.get(self._key(request.question), ())
        claims = []
        if required and request.firmware is None:
            matches = {
                (row["document_id"], sha256(row["excerpt"].encode()).hexdigest()): row
                for row in rows
            }
            if all(source in matches for source in required):
                claims = [
                    {
                        "text": matches[source]["excerpt"],
                        "evidence_ids": [matches[source]["evidence_id"]],
                    }
                    for source in required
                ]
        return {
            "claims": claims,
            "abstention_reason": None if claims else "insufficient_evidence",
            "finish_reason": "stop",
            "output_tokens": None,
        }
