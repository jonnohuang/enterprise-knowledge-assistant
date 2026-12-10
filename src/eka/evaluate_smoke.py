"""Verify or exercise the immutable EKA 2.2 synthetic Gemini smoke."""

import argparse
import json
import sys
import warnings
from getpass import GetPassWarning, getpass
from hashlib import sha256
from os import getenv
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from time import monotonic

from .egress import SyntheticEgressPolicy
from .embeddings import DocumentEmbeddingInput
from .gemini_http import (
    _ENDPOINT,
    LIVE_EMBEDDING_PROFILE,
    SANDBOX_PLACEHOLDER_PREFIX,
    GeminiHTTP,
    SmokeLimits,
    _request,
    _request_payload,
    check_curl,
)
from .generation import GenerationInput, SourceExcerpt
from .hosted import (
    GENERATION_INSTRUCTION,
    GENERATION_MODEL,
    MAX_OUTPUT_TOKENS,
    GeminiEmbedding,
    GeminiGeneration,
    GenerationRequest,
    HostedFailure,
)
from .ingest import canonical_json
from .query import QueryService
from .retrieval import VectorStore

FIXTURES = Path(__file__).resolve().parents[2] / "evaluation" / "gemini-smoke"
FIXTURE_DIGEST = "04f0668861a717f82da7ace28d3f2426843264f2e949e5fcb5c99f72767e98c9"
_FILES = ("case.json", "corpus/manifest.json", "corpus/training-dial.md")
DISCOVERY_APPROVAL = "EAEP-2026-12-09-EKA22-GEMINI-SMOKE-01-A1"
APPROVED_LIMITS = SmokeLimits(1024, 4096, 150, 250, 1500, 2_100_000)
_PREFLIGHT_TIMEOUT_SECONDS = 5.0


def load_fixtures(root: Path = FIXTURES) -> dict[str, bytes]:
    try:
        files = {name: (root / name).read_bytes() for name in _FILES}
        manifest = "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in files.items())
        if (
            sha256(manifest.encode()).hexdigest() == FIXTURE_DIGEST
            and (root / "fixtures.sha256").read_bytes() == manifest.encode()
        ):
            return files
    except OSError:
        pass
    raise ValueError("Gemini smoke fixture checksum mismatch")


def _preflight(transport: GeminiHTTP, request: GenerationInput, report: dict):
    report.update(attempts=0, input_tokens={}, elapsed_ms={})

    def call(model, operation, body=None):
        report["check"] = operation
        report["attempts"] += 1
        report.pop("http_status", None)
        suffix = "" if body is None else ":countTokens"
        started = monotonic()
        try:
            status, raw = _request(
                f"{_ENDPOINT}/models/{model}{suffix}",
                transport.api_key,
                None if body is None else json.dumps(body, separators=(",", ":")),
                started + _PREFLIGHT_TIMEOUT_SECONDS,
            )
        except TimeoutExpired:
            raise HostedFailure("timeout") from None
        finally:
            report["elapsed_ms"][operation] = round((monotonic() - started) * 1000)
        report["http_status"] = status
        if status != 200:
            raise HostedFailure("quota" if status == 429 else "unavailable")
        return json.loads(raw)

    embedding = LIVE_EMBEDDING_PROFILE.name
    limits = transport.limits
    for model, method, input_limit, output_limit in (
        (embedding, "embedContent", limits.embedding_input, 0),
        (GENERATION_MODEL, "generateContent", limits.generation_input, MAX_OUTPUT_TOKENS),
    ):
        info = call(model, f"{model}_metadata")
        methods = info["supportedGenerationMethods"]
        if (
            info["name"] != f"models/{model}"
            or type(methods) is not list
            or method not in methods
            or type(info["inputTokenLimit"]) is not int
            or info["inputTokenLimit"] < input_limit
            or (
                output_limit
                and (
                    type(info["outputTokenLimit"]) is not int
                    or info["outputTokenLimit"] < output_limit
                )
            )
        ):
            raise ValueError("Unexpected model metadata")

    _, payload = _request_payload(
        GenerationRequest(GENERATION_MODEL, GENERATION_INSTRUCTION, request, MAX_OUTPUT_TOKENS)
    )
    (source,) = request.evidence
    for label, model, body, limit in (
        (
            "document",
            embedding,
            {"contents": [{"parts": [{"text": source.excerpt}]}]},
            limits.embedding_input,
        ),
        (
            "query",
            embedding,
            {"contents": [{"parts": [{"text": request.question}]}]},
            limits.embedding_input,
        ),
        (
            "generation",
            GENERATION_MODEL,
            {"generateContentRequest": {"model": f"models/{GENERATION_MODEL}", **payload}},
            limits.generation_input,
        ),
    ):
        count = call(model, f"{label}_count", body)["totalTokens"]
        if type(count) is not int or not 0 < count <= limit:
            raise ValueError("Invalid Gemini preflight input token count")
        report["input_tokens"][label] = count
    report["check"] = "passed"


def evaluate_smoke(transport: GeminiHTTP, *, preflight: dict | None = None):
    if transport.discover_generation_version and preflight is None:
        raise ValueError("Gemini discovery requires preflight")
    preparation = preflight if preflight is not None else {}
    preparation["local_check"] = "fixture"
    files = load_fixtures()
    case = json.loads(files["case.json"])
    principal, question = case["principal"], case["question"]
    preparation["local_check"] = "workspace"
    with TemporaryDirectory(prefix="eka-gemini-smoke-") as directory:
        # Only canonicalize the private workspace we just created. Ingestion still
        # checks every component of the corpus path and rejects symlinks in it.
        root = Path(directory).resolve(strict=True) / "corpus"
        root.mkdir()
        for name in _FILES[1:]:
            (root / Path(name).name).write_bytes(files[name])
        db = root.parent / "smoke.db"
        preparation["local_check"] = "database"
        with VectorStore(db) as store:
            preparation["local_check"] = "corpus_publication"
            generation = store.publish(root, expected_generation=0)
            preparation["local_check"] = "corpus_authorization"
            (row,) = store.candidates(principal)
            if row["document_id"] != case["document"] or row["excerpt"] != case["excerpt"]:
                raise ValueError("Unexpected Gemini smoke corpus")
            document = DocumentEmbeddingInput(
                case["chunk_id"], canonical_json(case["visibility"]), case["excerpt"]
            )
            preparation["local_check"] = "evidence_id"
            evidence_id = store.next_indexed_evidence_id(
                document.chunk_id, expected_generation=generation
            )
            request = GenerationInput(question, None, (SourceExcerpt(evidence_id, document.text),))
            policy = SyntheticEgressPolicy(
                documents=frozenset({document}),
                questions=frozenset({question}),
                generation_requests=frozenset({request}),
            )
            embedding = GeminiEmbedding(transport, policy, profile=LIVE_EMBEDDING_PROFILE)
            if preflight is not None:
                preflight["local_check"] = "egress_policy"
                policy.check_documents((document,))
                policy.check_question((question,))
                policy.check_generation(request)
                del preflight["local_check"]
                _preflight(transport, request, preflight)
            store.build_index(embedding, expected_generation=generation)
            build = store.current_build(embedding)
        with VectorStore(db, read_only=True) as store:
            store.revalidate(principal, build, (evidence_id,))
            result = QueryService(store, embedding, GeminiGeneration(transport, policy)).query(
                principal, question
            )
        return (
            result.status == "answered"
            and len(result.claims) == 1
            and result.claims[0].text == case["excerpt"]
            and result.claims[0].evidence_ids == (evidence_id,)
            and len(result.evidence) == 1
            and result.evidence[0].document_id == case["document"]
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode")
    commands.add_parser("verify", help="Verify frozen fixture bytes locally.")
    live = commands.add_parser(
        "live", help="Run authorized preflight and conditional inference once."
    )
    live.add_argument("--approval", required=True)
    version = live.add_mutually_exclusive_group(required=True)
    version.add_argument("--expected-generation-version")
    version.add_argument("--discover-generation-version", action="store_true")
    live.add_argument("--confirm-free-tier", action="store_true", required=True)
    live.add_argument("--sandbox-credential", action="store_true")
    live.add_argument("--embedding-input", type=int, default=APPROVED_LIMITS.embedding_input)
    live.add_argument("--generation-input", type=int, default=APPROVED_LIMITS.generation_input)
    live.add_argument("--embedding-rate", type=int, default=APPROVED_LIMITS.embedding_rate)
    live.add_argument(
        "--generation-input-rate", type=int, default=APPROVED_LIMITS.generation_input_rate
    )
    live.add_argument(
        "--generation-output-rate", type=int, default=APPROVED_LIMITS.generation_output_rate
    )
    live.add_argument("--spend-cap", type=int, default=APPROVED_LIMITS.spend)
    args = parser.parse_args()
    try:
        load_fixtures()
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    report = {"fixtures_sha256": FIXTURE_DIGEST}
    if args.mode != "live":
        print(json.dumps(dict(report, status="verified"), sort_keys=True))
        return

    try:
        if not args.approval.strip():
            raise ValueError("An EAEP approval reference is required")
        limits = SmokeLimits(
            args.embedding_input,
            args.generation_input,
            args.embedding_rate,
            args.generation_input_rate,
            args.generation_output_rate,
            args.spend_cap,
        )
        if (args.approval == DISCOVERY_APPROVAL and limits != APPROVED_LIMITS) or (
            args.discover_generation_version and args.approval != DISCOVERY_APPROVAL
        ):
            raise ValueError("Gemini first-smoke approval or limits mismatch")
        check_curl()
        if args.sandbox_credential:
            key = getenv("GEMINI_API_KEY", "")
            if not key.startswith(SANDBOX_PLACEHOLDER_PREFIX):
                raise ValueError(
                    "GEMINI_API_KEY must contain a Docker sandbox credential placeholder"
                )
        else:
            if not sys.stdin.isatty():
                raise ValueError("An interactive terminal is required")
            with warnings.catch_warnings():
                warnings.simplefilter("error", GetPassWarning)
                key = getpass("Gemini smoke API key: ")
        transport = GeminiHTTP(
            key,
            args.expected_generation_version,
            limits,
            discover_generation_version=args.discover_generation_version,
        )
    except EOFError, GetPassWarning, KeyboardInterrupt:
        parser.exit(1, "Gemini credential input cancelled or unavailable.\n")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")

    preflight = {}
    try:
        status = "passed" if evaluate_smoke(transport, preflight=preflight) else "integrity_failed"
    except KeyboardInterrupt:
        status = "cancelled"
    except HostedFailure as exc:
        status = exc.reason
    except Exception:
        if "local_check" in preflight:
            status = "local_preparation_failed"
        else:
            status = transport.failure or (
                "preflight_failed" if preflight.get("check") != "passed" else "failed"
            )
    print(
        json.dumps(
            dict(
                report,
                status=status,
                preflight=preflight,
                usage=transport.usage(),
                inference_elapsed_ms=transport.elapsed_ms(),
                model_version=transport.observed_generation_version,
                generation_validation=transport.generation_validation,
            ),
            sort_keys=True,
        )
    )
    sys.exit(0 if status == "passed" else 1)


if __name__ == "__main__":
    main()
