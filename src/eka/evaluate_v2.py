"""Score retrieval and curated-context generation separately on the v2 pilot fixtures."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .embeddings import OfflineEmbedding
from .generation import GenerationDraft, GenerationInput, SourceExcerpt
from .query import _validate_draft
from .retrieval import VectorStore

FIXTURES = Path("evaluation/v2")
SPLITS = ("development", "holdout")


def fixture_digest(root: Path) -> str:
    paths = sorted([*(root / "corpus").iterdir(), *(root / f"{split}.jsonl" for split in SPLITS)])
    expected = "".join(
        f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(root).as_posix()}\n"
        for path in paths
    )
    if (root / "fixtures.sha256").read_text() != expected:
        raise ValueError("V2 fixture checksum mismatch")
    return sha256(expected.encode()).hexdigest()


def fixture_generation(request: GenerationInput) -> GenerationDraft:
    """Exercise excerpt-level scoring with a deterministic lexical fixture adapter."""
    terms = set(re.findall(r"[a-z]{4,}", request.question.lower()))
    claims = []
    for item in request.evidence:
        excerpt_terms = set(re.findall(r"[a-z]{4,}", item.excerpt.lower()))
        if len(terms & excerpt_terms) >= 3:
            claims.append({"text": item.excerpt, "evidence_ids": [item.evidence_id]})
            break
    return {
        "claims": claims,
        "abstention_reason": None if claims else "insufficient_evidence",
        "finish_reason": "stop",
        "output_tokens": None,
    }


def curated_context(store, case):
    authorized = {
        row["document_id"]: row
        for row in store.candidates(case["principal"])
        if not row["firmware"] or case["firmware"] in row["firmware"]
    }
    curated = case["curated_documents"]
    if (
        len(curated) != len(set(curated))
        or any(doc not in authorized or doc in case["forbidden_documents"] for doc in curated)
        or any(
            fact["document"] not in curated
            or fact["contains"] not in authorized[fact["document"]]["excerpt"]
            for fact in case["facts"]
        )
    ):
        raise ValueError(f"Invalid curated context for {case['id']}")
    return {authorized[doc]["evidence_id"]: authorized[doc] for doc in curated}


def score_case(store, embedding, case):
    ranked = store.search(
        case["principal"], case["question"], embedding, firmware=case["firmware"], top_k=5
    )
    hits = {row["document_id"] for row in ranked}
    forbidden = set(case["forbidden_documents"])
    facts = case["facts"]
    recalled = sum(fact["document"] in hits for fact in facts)
    curated = curated_context(store, case)
    request = GenerationInput(
        case["question"],
        case["firmware"],
        tuple(SourceExcerpt(key, row["excerpt"]) for key, row in curated.items()),
    )
    claims, reason = _validate_draft(fixture_generation(request))
    valid_refs = refs = supported = 0
    covered = set()
    for claim in claims:
        documents = set()
        for key in claim.evidence_ids:
            refs += 1
            row = curated.get(key)
            if row is not None and row["excerpt"] == claim.text:
                valid_refs += 1
                documents.add(row["document_id"])
        matched = {
            i
            for i, fact in enumerate(facts)
            if fact["document"] in documents and fact["contains"] in claim.text
        }
        supported += bool(matched)
        covered.update(matched)
    return {
        "recalled": recalled,
        "facts": len(facts),
        "retrieval_scope_violation": bool(hits & forbidden),
        "correct_answer": bool(facts)
        and len(covered) == len(facts)
        and supported == len(claims)
        and valid_refs == refs,
        "abstained": reason is not None,
        "citation_integrity": [valid_refs, refs],
        "literal_claim_matches": [supported, len(claims)],
    }


def score_split(store, embedding, cases):
    details = {case["id"]: score_case(store, embedding, case) for case in cases}
    answerable = [row for row in details.values() if row["facts"]]
    unanswerable = [row for row in details.values() if not row["facts"]]
    return {
        "retrieval": {
            "macro_recall_at_5": [
                sum(row["recalled"] / row["facts"] for row in answerable),
                len(answerable),
            ],
            "forbidden_scope_cases": [
                sum(row["retrieval_scope_violation"] for row in details.values()),
                len(details),
            ],
        },
        "curated_generation": {
            "scripted_correctness": [
                sum(row["correct_answer"] for row in answerable),
                len(answerable),
            ],
            "abstention_recall": [sum(row["abstained"] for row in unanswerable), len(unanswerable)],
            "citation_integrity": [
                sum(row["citation_integrity"][i] for row in details.values()) for i in range(2)
            ],
            "literal_claim_matches": [
                sum(row["literal_claim_matches"][i] for row in details.values()) for i in range(2)
            ],
        },
        "cases": details,
    }


def evaluate(root: Path = FIXTURES):
    digest = fixture_digest(root)
    cases = {
        split: [json.loads(line) for line in (root / f"{split}.jsonl").read_text().splitlines()]
        for split in SPLITS
    }
    all_cases = cases["development"] + cases["holdout"]
    development_scenarios = {row["scenario"] for row in cases["development"]}
    if len({case["id"] for case in all_cases}) != len(
        all_cases
    ) or development_scenarios.intersection(row["scenario"] for row in cases["holdout"]):
        raise ValueError("V2 case IDs or scenarios overlap")

    report = {"dataset": "v2-pilot", "fixtures_sha256": digest}
    with TemporaryDirectory() as directory, VectorStore(Path(directory) / "evaluation.db") as store:
        embedding = OfflineEmbedding()
        generation = store.publish(root / "corpus", expected_generation=store.generation)
        store.build_index(embedding, expected_generation=generation)
        for split, rows in cases.items():
            report[split] = score_split(store, embedding, rows)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Require scope and citation integrity."
    )
    args = parser.parse_args()
    report = evaluate()
    print(json.dumps(report, sort_keys=True, indent=2))
    if args.check:
        for split in SPLITS:
            result = report[split]
            valid, total = result["curated_generation"]["citation_integrity"]
            if not total or valid != total or result["retrieval"]["forbidden_scope_cases"][0]:
                parser.exit(1, "V2 evaluation integrity or authorization gate failed.\n")


if __name__ == "__main__":
    main()
