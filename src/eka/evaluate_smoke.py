"""Verify or exercise the immutable EKA 2.2 synthetic Gemini smoke."""

import argparse
import json
import sys
import warnings
from getpass import GetPassWarning, getpass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .egress import SyntheticEgressPolicy
from .embeddings import DocumentEmbeddingInput
from .gemini_http import LIVE_EMBEDDING_PROFILE, GeminiHTTP, SmokeLimits, check_curl
from .generation import GenerationInput, SourceExcerpt
from .hosted import GeminiEmbedding, GeminiGeneration, GeminiTransport
from .ingest import canonical_json
from .query import QueryService
from .retrieval import VectorStore, indexed_evidence_id

FIXTURES = Path(__file__).resolve().parents[2] / "evaluation" / "gemini-smoke"
FIXTURE_DIGEST = "04f0668861a717f82da7ace28d3f2426843264f2e949e5fcb5c99f72767e98c9"
_FILES = ("case.json", "corpus/manifest.json", "corpus/training-dial.md")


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


def evaluate_smoke(transport: GeminiTransport):
    files = load_fixtures()
    case = json.loads(files["case.json"])
    principal, question = case["principal"], case["question"]
    with TemporaryDirectory(prefix="eka-gemini-smoke-") as directory:
        root = Path(directory) / "corpus"
        root.mkdir()
        for name in _FILES[1:]:
            (root / Path(name).name).write_bytes(files[name])
        db = root.parent / "smoke.db"
        with VectorStore(db) as store:
            generation = store.publish(root, expected_generation=0)
            (row,) = store.candidates(principal)
            if row["document_id"] != case["document"] or row["excerpt"] != case["excerpt"]:
                raise ValueError("Unexpected Gemini smoke corpus")
            document = DocumentEmbeddingInput(
                case["chunk_id"], canonical_json(case["visibility"]), case["excerpt"]
            )
            questions = frozenset({question})
            embedding = GeminiEmbedding(
                transport,
                SyntheticEgressPolicy(documents=frozenset({document}), questions=questions),
                profile=LIVE_EMBEDDING_PROFILE,
            )
            store.build_index(embedding, expected_generation=generation)
            build = store.current_build(embedding)
        with VectorStore(db, read_only=True) as store:
            evidence_id = indexed_evidence_id(
                build.namespace, build.corpus_generation, build.index_generation, document.chunk_id
            )
            store.revalidate(principal, build, (evidence_id,))
            request = GenerationInput(question, None, (SourceExcerpt(evidence_id, document.text),))
            provider = GeminiGeneration(
                transport,
                SyntheticEgressPolicy(
                    questions=questions, generation_requests=frozenset({request})
                ),
            )
            result = QueryService(store, embedding, provider).query(principal, question)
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
    live = commands.add_parser("live", help="Run once after EAEP authorization to dispatch.")
    live.add_argument("--approval", required=True, help="EAEP authorization-to-dispatch reference.")
    live.add_argument("--expected-generation-version", required=True)
    live.add_argument("--embedding-input", type=int, required=True)
    live.add_argument("--generation-input", type=int, required=True)
    live.add_argument("--embedding-rate", type=int, required=True)
    live.add_argument("--generation-input-rate", type=int, required=True)
    live.add_argument("--generation-output-rate", type=int, required=True)
    live.add_argument("--spend-cap", type=int, required=True, help="Approved cap in nano-USD.")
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
        if not args.approval.strip() or not sys.stdin.isatty():
            raise ValueError("An EAEP approval reference and interactive terminal are required")
        limits = SmokeLimits(
            args.embedding_input,
            args.generation_input,
            args.embedding_rate,
            args.generation_input_rate,
            args.generation_output_rate,
            args.spend_cap,
        )
        check_curl()
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            transport = GeminiHTTP(
                getpass("Gemini smoke API key: "), args.expected_generation_version, limits
            )
    except EOFError, GetPassWarning, KeyboardInterrupt:
        parser.exit(1, "Gemini credential input cancelled or unavailable.\n")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")

    try:
        status = "passed" if evaluate_smoke(transport) else "integrity_failed"
    except KeyboardInterrupt:
        status = "cancelled"
    except Exception:
        status = transport.failure or "failed"
    print(json.dumps(dict(report, status=status, usage=transport.usage()), sort_keys=True))
    sys.exit(0 if status == "passed" else 1)


if __name__ == "__main__":
    main()
