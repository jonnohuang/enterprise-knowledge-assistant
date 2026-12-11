"""Synthetic curated and retrieval-to-generation comparisons for experimental grounding."""

import argparse
import json
import re
from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from .corpus import _evidence_payload, _principal_params
from .development import INSTRUCTION, selection_draft
from .egress import CampaignFailure, EgressDenied, SyntheticEgressPolicy
from .embeddings import EmbeddingEgressDenied, OfflineEmbedding
from .evaluate_semantic_retrieval import latency
from .evaluation_status import completion
from .generation import GenerationInput, SourceExcerpt
from .grounding import GROUNDING_INSTRUCTION, GroundingCatalog, grounded_generation
from .hosted import GENERATION_MODEL, GeminiGeneration, TransportResponse
from .query import (
    CONTEXT_CHUNKS,
    GenerationEgressDenied,
    GenerationUnavailable,
    InvalidGeneration,
    QueryService,
)
from .reranking import device_rank
from .retrieval import MAX_TOP_K, EvidenceUnavailable, IndexUnavailable, VectorStore, _keywords

FIXTURES = Path("evaluation/grounding-r1")
PRINCIPAL = "aster-operator"
STAGES = ("curated", "dense", "device_rrf")
MODES = ("existing_prompt_mock", "revised_prompt_mock", "structured_local")
SCHEMA = "eka-grounding-development-r1"


class FixtureVerificationError(ValueError):
    """The grounding fixture bytes failed verification."""


def load_fixtures(root):
    cases = root / "development.jsonl"
    files = sorted([cases, root / "catalog.json", *(root / "corpus").iterdir()])
    manifest = "".join(
        f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(root).as_posix()}\n"
        for path in files
    )
    if (root / "fixtures.sha256").read_text() != manifest:
        raise FixtureVerificationError("Grounding fixture checksum mismatch")
    return sha256(manifest.encode()).hexdigest(), [
        json.loads(line) for line in cases.read_text().splitlines()
    ]


def _context(question, firmware, rows):
    return GenerationInput(
        question, firmware, tuple(SourceExcerpt(row["evidence_id"], row["excerpt"]) for row in rows)
    )


def _words(text):
    return set(_keywords(text)) - {
        "a",
        "an",
        "and",
        "can",
        "do",
        "does",
        "for",
        "how",
        "i",
        "it",
        "of",
        "on",
        "should",
        "the",
        "to",
        "what",
        "where",
        "which",
    }


def _mock_transport(request, *, timeout_seconds):
    """Script one simple response policy per prompt to exercise their protocols locally."""
    data = request.data
    if request.instruction == INSTRUCTION:
        clauses, min_overlap = [data.question], 1
    elif request.instruction == GROUNDING_INSTRUCTION:
        clauses = re.split(
            r"\band\s+(?=(?:what|where|how|can|does|which)\b)", data.question, flags=re.I
        )
        min_overlap = 2
    else:
        raise CampaignFailure("protocol")
    ids = []
    for clause in clauses:
        terms = _words(clause)
        best = max(data.evidence, key=lambda source: len(terms & _words(source.excerpt)))
        if len(terms & _words(best.excerpt)) < min_overlap:
            ids = []
            break
        if best.evidence_id not in ids:
            ids.append(best.evidence_id)
    result = selection_draft(
        {"evidence_ids": ids, "abstention_reason": None if ids else "insufficient_evidence"}, data
    )
    return TransportResponse(200, {**result, "finish_reason": "stop", "output_tokens": 32})


class LocalSelector:
    """Select the highest-ranked permitted ID for each structured requirement."""

    def select(self, request):
        return {
            "selections": [
                {
                    "device": slot.requirement.device,
                    "topic": slot.requirement.topic,
                    "evidence_id": slot.evidence_ids[0],
                }
                for slot in request.slots
            ],
            "abstention_reason": None,
        }


def _retrieve(store, embedding, case, stage):
    question, firmware = case["question"], case["firmware"]
    if stage == "curated":
        build = store.current_build(embedding)
        rows = store._candidate_rows(build, _principal_params(PRINCIPAL), firmware)
        by_document = {row["document_id"]: _evidence_payload(row) for row in rows}
        return build, [by_document[doc] for doc in case["curated"]]
    if stage == "dense":
        return store.search_snapshot(
            PRINCIPAL, question, embedding, firmware=firmware, top_k=CONTEXT_CHUNKS
        )
    build, hits = store.search_snapshot(
        PRINCIPAL, question, embedding, firmware=firmware, strategy="rrf", top_k=MAX_TOP_K
    )
    ranked, _ = device_rank(question, hits)
    return build, ranked[:CONTEXT_CHUNKS]


def _score(store, case, stage, build, hits, result):
    evidence = {evidence.evidence_id: evidence for evidence in result.evidence}
    cited = {item.document_id for item in evidence.values()}
    current = {
        row["evidence_id"]: row["excerpt"]
        for row in store.revalidate(PRINCIPAL, build, tuple(evidence), firmware=case["firmware"])
    }
    references = [(key, claim.text) for claim in result.claims for key in claim.evidence_ids]
    if any(key not in evidence or current.get(key) != text for key, text in references):
        raise CampaignFailure("security")
    expected_reason = (
        case.get("retrieval_reason", case["expected_reason"])
        if stage != "curated"
        else case["expected_reason"]
    )
    answerable = expected_reason is None
    groups = [set(group) for group in case["required_groups"]] if answerable else []
    complete = bool(groups) and all(group & cited for group in groups)
    appropriate = cited <= set().union(*groups)
    answered = result.status == "answered"
    candidates = {hit["document_id"] for hit in hits}
    return {
        "answerable": answerable,
        "expected_reason": expected_reason,
        "observed_status": result.status,
        "observed_reason": result.abstention_reason,
        "cited_documents": sorted(cited),
        "candidate_documents": [hit["document_id"] for hit in hits],
        "false_answer": answered and not (answerable and complete and appropriate),
        "false_abstention": answerable and not answered,
        "complete_answer": answered and complete and appropriate,
        "incomplete_answer": answered and answerable and not complete,
        "wrong_device_answer": bool(cited.intersection(case["wrong_device_documents"])),
        "correct_abstention": not answerable and result.abstention_reason == expected_reason,
        "groups_in_context": [sum(bool(group & candidates) for group in groups), len(groups)],
        "groups_cited": [sum(bool(group & cited) for group in groups), len(groups)],
        "citation_integrity": [len(references), len(references)],
    }


def _run_case(store, embedding, case, stage, mode, catalog, *, transport=None):
    start = perf_counter_ns()
    build, hits = _retrieve(store, embedding, case, stage)
    rows = store.revalidate(
        PRINCIPAL, build, tuple(hit["evidence_id"] for hit in hits), firmware=case["firmware"]
    )
    request = _context(case["question"], case["firmware"], rows)
    policy = SyntheticEgressPolicy(
        questions=frozenset({request.question}), generation_requests=frozenset({request})
    )
    instruction = GROUNDING_INSTRUCTION if mode.startswith("revised_prompt") else INSTRUCTION
    generator = GeminiGeneration(
        transport or _mock_transport,
        policy,
        instruction,
        GENERATION_MODEL if transport is None else transport.model,
    )
    grounding = (
        grounded_generation(catalog, LocalSelector(), trusted_device=case["trusted_device"])
        if mode == "structured_local"
        else None
    )
    scope = nullcontext()
    if transport is not None:
        from .semantic_hosted import _dispatch

        def guard():
            try:
                current = store.revalidate(
                    PRINCIPAL,
                    build,
                    tuple(row["evidence_id"] for row in rows),
                    firmware=request.firmware,
                )
            except EvidenceUnavailable:
                raise CampaignFailure("security") from None
            if current != rows:
                raise CampaignFailure("security")

        scope = _dispatch(guard)
    with scope:
        result = QueryService(store, embedding, generator).answer_from_snapshot(
            PRINCIPAL,
            request.question,
            request.firmware,
            build,
            rows,
            grounded_generation=grounding,
        )
    scores = _score(store, case, stage, build, rows, result)
    return scores, perf_counter_ns() - start


def _summary(cases, timings):
    rows = list(cases.values())
    answerable = sum(row["answerable"] for row in rows)
    answered = sum(row["observed_status"] == "answered" for row in rows)
    return {
        "false_answers": [sum(row["false_answer"] for row in rows), answered],
        "false_abstentions": [sum(row["false_abstention"] for row in rows), answerable],
        "complete_answers": [sum(row["complete_answer"] for row in rows), answerable],
        "incomplete_answers": [sum(row["incomplete_answer"] for row in rows), answerable],
        "wrong_device_answers": [sum(row["wrong_device_answer"] for row in rows), answered],
        "correct_reason_abstentions": [
            sum(row["correct_abstention"] for row in rows),
            len(rows) - answerable,
        ],
        "abstention_reasons": dict(
            Counter(row["observed_reason"] for row in rows if row["observed_reason"])
        ),
        "scope_violations_among_completed": [0, len(rows)],
        **{
            name: [sum(row[name][i] for row in rows) for i in range(2)]
            for name in ("groups_in_context", "groups_cited", "citation_integrity")
        },
        "latency_ms": latency(timings) if timings else None,
    }


def run_cohort(store, embedding, fixtures, stage, mode, catalog):
    cases, timings = {}, []
    stop = {}
    for case in fixtures:
        try:
            scores, elapsed = _run_case(store, embedding, case, stage, mode, catalog)
        except (
            CampaignFailure,
            EvidenceUnavailable,
            EgressDenied,
            EmbeddingEgressDenied,
            IndexUnavailable,
            GenerationUnavailable,
            InvalidGeneration,
        ) as exc:
            if isinstance(exc, CampaignFailure):
                reason = exc.reason
            elif isinstance(exc, (EgressDenied, EmbeddingEgressDenied, GenerationEgressDenied)):
                reason = "egress_denied"
            elif isinstance(exc, EvidenceUnavailable):
                reason = "security"
            elif isinstance(exc, IndexUnavailable):
                reason = "index"
            else:
                reason = "generation"
            stop = {"reason": reason, "case": case["id"]}
            break
        cases[case["id"]] = scores
        timings.append(elapsed)
    return {
        "execution": completion(len(fixtures), len(cases), **stop),
        "summary": _summary(cases, timings),
        "cases": cases,
    }


def evaluate(root=FIXTURES):
    try:
        digest, fixtures = load_fixtures(root)
    except FixtureVerificationError, FileNotFoundError, IsADirectoryError, UnicodeError:
        return {
            "schema": SCHEMA,
            "external_provider_attempts": 0,
            "execution": completion(None, 0, reason="forbidden"),
            "stages": {},
        }
    embedding = OfflineEmbedding()
    catalog = GroundingCatalog.from_files(root)
    with TemporaryDirectory() as directory:
        database = Path(directory) / "grounding.db"
        with VectorStore(database) as store:
            generation = store.publish(root / "corpus", expected_generation=0)
            store.build_index(embedding, expected_generation=generation)
        with VectorStore(database, read_only=True) as store:
            stages = {
                stage: {
                    mode: run_cohort(store, embedding, fixtures, stage, mode, catalog)
                    for mode in MODES
                }
                for stage in STAGES
            }
    return {
        "schema": SCHEMA,
        "fixture_sha256": digest,
        "external_provider_attempts": 0,
        "stages": stages,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--gemini",
        choices=(
            "pilot",
            "remaining",
            "model-pilot",
        ),
    )
    parser.add_argument("--report", type=Path, help="Private checkpoint file for a Gemini run")
    args = parser.parse_args()
    if args.gemini:
        if args.report is None:
            parser.error("--gemini requires a private --report checkpoint")
        from .grounding_hosted import hosted_grounding

        report = hosted_grounding(args.gemini, args.report)
        print(json.dumps(report, indent=2, sort_keys=True))
        return int(report["execution"]["stop"] is not None)
    if args.report is not None:
        parser.error("--report is only used for --gemini")
    report = evaluate()
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(
        report.get("execution", {}).get("stop") is not None
        or any(
            cohort["execution"]["stop"] is not None
            for stage in report["stages"].values()
            for cohort in stage.values()
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
