"""Paired Gemini prompt evaluation over fixed, approved synthetic excerpts."""

import json
import os
import shutil
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .development import INSTRUCTION, MAX_ATTEMPTS, DevelopmentTransport
from .egress import CampaignFailure, EgressDenied
from .embeddings import OfflineEmbedding
from .evaluate_development import _report_lock, _save
from .evaluate_grounding import FIXTURES, _run_case, _summary, load_fixtures
from .evaluation_status import completion
from .grounding import GROUNDING_INSTRUCTION, GroundingCatalog
from .hosted import GENERATION_MODEL
from .query import GenerationEgressDenied, GenerationUnavailable, InvalidGeneration
from .retrieval import EvidenceUnavailable, IndexUnavailable, VectorStore
from .semantic_hosted import APPROVAL, LEDGER_NAME, _private, _remaining, _usage_report

FIXTURE_DIGEST = "44a3a4077d45d65e1eb0cbd130b7459bd6d540bfcfe886afabc6d65bc58ef6bf"
PILOT = frozenset(
    {
        "exact-alias",
        "two-devices-split",
        "firmware-needed",
        "conflicting-indicator",
        "multipart-incomplete",
        "multipart-complete",
        "unsupported-capability",
        "unmodeled-precondition",
    }
)
HOSTED_MODES = ("existing_prompt", "revised_prompt")
MODES = (*HOSTED_MODES, "structured_local")
MODEL_PILOT = frozenset(
    {
        "exact-alias",
        "two-devices-split",
        "firmware-needed",
        "conflicting-indicator",
        "ambiguous-name",
        "multipart-incomplete",
    }
)


def _result(metadata, progress, ledger, previous_stop=None, *, modes=MODES):
    cases = progress["cases"]
    paired = {name: entries for name, entries in cases.items() if set(entries) == set(modes)}
    usage = (
        _usage_report(ledger, progress["reservations"])
        if progress["reservations"]
        else {"provider_attempts": 0}
    )
    return {
        **metadata,
        "execution": completion(len(metadata["case_ids"]), len(paired), **(previous_stop or {})),
        **usage,
        "provider_version": progress["version"],
        "quota_before": progress["quota_before"],
        "quota_after": _remaining(ledger, metadata["model"]),
        "summary": {
            mode: _summary(
                {name: entries[mode]["score"] for name, entries in paired.items()},
                [entries[mode]["elapsed_ns"] for entries in paired.values()],
            )
            for mode in modes
        },
        "cases": cases,
    }


def _stop_reason(exc):
    if isinstance(exc, CampaignFailure):
        return exc.reason
    if isinstance(exc, (GenerationEgressDenied, EgressDenied)):
        return "egress_denied"
    if isinstance(exc, EvidenceUnavailable):
        return "security"
    if isinstance(exc, IndexUnavailable):
        return "index"
    return "generation"


def _run_cases(store, embedding, catalog, cases, progress, checkpoint, transport, hosted_modes):
    completed = progress["cases"]
    for index, case in enumerate(cases):
        results = completed.setdefault(case["id"], {})
        modes = hosted_modes if index % 2 == 0 else hosted_modes[::-1]
        for mode in (*modes, "structured_local"):
            if mode in results:
                continue
            try:
                score, elapsed = _run_case(
                    store,
                    embedding,
                    case,
                    "curated",
                    mode,
                    catalog,
                    transport=transport if mode in hosted_modes else None,
                )
            except (
                CampaignFailure,
                GenerationUnavailable,
                InvalidGeneration,
                IndexUnavailable,
                EgressDenied,
            ) as exc:
                return {"reason": _stop_reason(exc), "case": case["id"]}
            results[mode] = {"score": score, "elapsed_ns": elapsed}
            progress["version"] = transport.version
            _save(checkpoint, progress)
    return None


def hosted_grounding(split, checkpoint):
    model = os.getenv("EKA_GENERATION_MODEL", GENERATION_MODEL)
    if split != "model-pilot" and model != GENERATION_MODEL:
        raise ValueError("Hosted grounding uses Gemini 3.1 Flash-Lite")
    hosted_modes = ("revised_prompt",) if split == "model-pilot" else HOSTED_MODES
    modes = (*hosted_modes, "structured_local")
    shared = Path.home() / ".local/share/eka/eka23-development"
    _private(shared, 0o700)
    ledger = shared / LEDGER_NAME
    checkpoint = checkpoint.absolute()
    _private(checkpoint.parent, 0o700)
    with TemporaryDirectory() as directory, _report_lock(checkpoint):
        root = shutil.copytree(FIXTURES, Path(directory) / "fixtures")
        digest, fixtures = load_fixtures(root)
        if digest != FIXTURE_DIGEST:
            raise CampaignFailure("forbidden")
        cases = [
            case
            for case in fixtures
            if (
                case["id"] in MODEL_PILOT
                if split == "model-pilot"
                else (case["id"] in PILOT) == (split == "pilot")
            )
        ]
        # Empty-context cases exercise local abstention without a model call.
        metadata = {
            "schema": "eka-hosted-grounding-r1",
            "authorization": APPROVAL,
            "fixture_sha256": digest,
            "split": split,
            "model": model,
            "case_ids": [case["id"] for case in cases],
            "prompt_sha256": {
                mode: sha256(prompt.encode()).hexdigest()
                for mode, prompt in zip(
                    HOSTED_MODES, (INSTRUCTION, GROUNDING_INSTRUCTION), strict=True
                )
            },
        }
        quota = _remaining(ledger, model)
        if checkpoint.exists() or checkpoint.is_symlink():
            _private(checkpoint, 0o600)
            progress = json.loads(checkpoint.read_text())
            if progress["configuration"] != metadata:
                raise ValueError("Grounding checkpoint belongs to a different experiment")
        else:
            progress = {
                "configuration": metadata,
                "quota_before": quota,
                "cases": {},
                "reservations": [],
                "version": None,
            }
        pending_calls = sum(
            mode not in progress["cases"].get(case["id"], {})
            for case in cases
            if case["curated"]
            for mode in hosted_modes
        )
        if pending_calls * MAX_ATTEMPTS > quota["remaining"]:
            return _result(
                metadata, progress, ledger, {"reason": "insufficient_daily_allowance"}, modes=modes
            )
        if all(set(progress["cases"].get(case["id"], {})) == set(modes) for case in cases):
            return _result(metadata, progress, ledger, modes=modes)

        def reserve(attempt):
            progress["reservations"].append(attempt)
            _save(checkpoint, progress)

        transport = DevelopmentTransport.from_env(
            existing_state=shared, expected_version=progress["version"], on_reservation=reserve
        )
        embedding = OfflineEmbedding()
        catalog = GroundingCatalog.from_files(root)
        database = Path(directory) / "grounding.db"
        with VectorStore(database) as store:
            generation = store.publish(root / "corpus", expected_generation=0)
            store.build_index(embedding, expected_generation=generation)
        with VectorStore(database, read_only=True) as store:
            stop = _run_cases(
                store, embedding, catalog, cases, progress, checkpoint, transport, hosted_modes
            )
        return _result(metadata, progress, ledger, stop, modes=modes)
