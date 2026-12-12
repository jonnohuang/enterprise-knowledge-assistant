"""Build and serve a local portfolio release from explicitly reviewed summaries."""

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from .development_quota import token_reserve
from .development_spend import CAP_NANO_USD, MAX_MODEL_OUTPUT, cost
from .embeddings import DocumentEmbeddingInput, OfflineEmbedding
from .gemini_http import _request_payload
from .hosted import MAX_OUTPUT_TOKENS, EmbeddingRequest
from .ingest import (
    canonical_json,
    digest,
    directory,
    is_slug,
    markdown_path,
    read_utf8,
    unique_keys,
)
from .portfolio_demo import CORPUS, PortfolioGuide, generate_passages
from .portfolio_hosted import PROFILE
from .retrieval import RetrievalStrategy, VectorStore
from .safety import screen
from .source_inventory import (
    LIBERTY,
    LIBERTY_COMMIT,
    LIBERTY_PAGE,
    MQ,
    MQ_BLOBS,
    MQ_COMMIT,
    SLUG,
    TECH,
    TECH_COMMIT,
    TECH_UPSTREAM,
    TECHNOTE,
    WIX,
    WIX_COMMIT,
    WIX_UPSTREAM,
)
from .sufficiency import compares_alternatives, select, terms

DATASETS = {
    WIX: (WIX_COMMIT, WIX_UPSTREAM),
    TECH: (TECH_COMMIT, TECH_UPSTREAM),
    LIBERTY: (LIBERTY_COMMIT,),
    MQ: (MQ_COMMIT,),
    "synthetic": ("scale-fixture-v1",),
}
ROLE = "aster-operator"
STRATEGY = RetrievalStrategy.SPARSE
BOUNDARY = {"documents": 1000, "question_chars": 1000}
_FIELDS = {
    "dataset",
    "revision",
    "source_id",
    "source_url",
    "source_hashes",
    "document_id",
    "path",
    "sha256",
    "title",
    "product",
    "topics",
    "versions",
    "rights",
    "privacy",
    "representation",
    "visibility",
    "provider_review",
}
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_SOURCE_HASH = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
_CHAT = re.compile(r"(?im)^\s*(?:user|assistant|customer|agent)\s*:")
_WIX_NOTICE = """WixQA knowledge-base corpus by Wix.com AI Research.
https://huggingface.co/datasets/Wix/WixQA

MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _normalize(text):
    text = unicodedata.normalize(
        "NFC", text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    )
    return "\n".join(line.rstrip() for line in text.strip().splitlines()) + "\n"


def _label(value):
    return (
        type(value) is str
        and 0 < len(value) <= 200
        and "\n" not in value
        and "\r" not in value
        and screen(value) is None
    )


def _list(value):
    return type(value) is list and len(value) <= 12 and all(_label(item) for item in value)


def _source_link(row):
    location = urlsplit(row["source_url"])
    if location.scheme != "https" or location.username or location.password or location.fragment:
        return False
    if row["dataset"] == WIX:
        return bool(
            SLUG.fullmatch(row["source_id"])
            and location.netloc == "support.wix.com"
            and location.path == "/en/article/" + row["source_id"].removesuffix(".md")
            and not location.query
        )
    if row["dataset"] == TECH:
        return bool(
            TECHNOTE.fullmatch(row["source_id"])
            and location.netloc == "www.ibm.com"
            and location.path == "/support/docview.wss"
            and location.query == "uid=" + row["source_id"].removesuffix(".txt")
        )
    if row["dataset"] == LIBERTY:
        return bool(
            LIBERTY_PAGE.fullmatch(row["source_id"])
            and location.netloc == "github.com"
            and location.path == f"/OpenLiberty/docs/blob/{LIBERTY_COMMIT}/{row['source_id']}"
            and not location.query
        )
    if row["dataset"] == MQ:
        return (
            row["source_id"] in MQ_BLOBS
            and location.netloc == "github.com"
            and location.path == f"/ibm-messaging/mq-container/blob/{MQ_COMMIT}/{row['source_id']}"
            and not location.query
        )
    return location.netloc == "example.invalid" and not location.query


def _validate_record(row):
    if (
        type(row) is not dict
        or not _FIELDS <= row.keys() <= _FIELDS | {"upstream_id", "attribution", "source_lines"}
        or row["dataset"] not in DATASETS
        or row["revision"] not in DATASETS[row["dataset"]]
        or (row["revision"] == WIX_UPSTREAM and not _label(row.get("upstream_id")))
        or ("upstream_id" in row and not _label(row["upstream_id"]))
        or ("attribution" in row and not _label(row["attribution"]))
        or (
            row["dataset"] == LIBERTY
            and (
                row["representation"] != "licensed-text"
                or row["provider_review"] is not None
                or not _label(row.get("attribution"))
                or not _valid_source_lines(row.get("source_lines"))
            )
        )
        or (
            row["dataset"] == MQ
            and (
                row["source_hashes"] != [MQ_BLOBS.get(row["source_id"])]
                or row["representation"] != "original-fact-summary"
                or not _label(row.get("attribution"))
            )
        )
        or not is_slug(row["document_id"])
        or not markdown_path(row["path"])
        or any(not _label(row[key]) for key in ("title", "product", "rights", "source_id"))
        or not _source_link(row)
        or type(row["source_hashes"]) is not list
        or not 1 <= len(row["source_hashes"]) <= 32
        or not all(
            type(value) is str and _SOURCE_HASH.fullmatch(value) for value in row["source_hashes"]
        )
        or not _list(row["topics"])
        or not row["topics"]
        or not _list(row["versions"])
        or not _HEX.fullmatch(row["sha256"])
        or row["privacy"] != "reviewed-public-facts"
        or row["representation"] not in {"original-fact-summary", "licensed-text"}
        or row["visibility"] not in {"public", "restricted-fixture"}
        or (row["provider_review"] is not None and not _label(row["provider_review"]))
        or (
            (row["visibility"] == "restricted-fixture" or row["dataset"] == "synthetic")
            and row["provider_review"] is not None
        )
        or (row["visibility"] == "restricted-fixture" and row["dataset"] != "synthetic")
    ):
        raise ValueError("Invalid reviewed-document metadata")


def _valid_source_lines(ranges):
    return (
        type(ranges) is list
        and 1 <= len(ranges) <= 4
        and all(
            type(pair) is list
            and len(pair) == 2
            and all(type(n) is int for n in pair)
            and 1 <= pair[0] <= pair[1]
            for pair in ranges
        )
    )


def _read_review(path):
    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    if (
        type(value) is not dict
        or not {"version", "review", "records"}
        <= value.keys()
        <= {"version", "review", "records", "examples"}
        or value["version"] != 1
        or not _label(value["review"])
        or type(value["records"]) is not list
        or not 1 <= len(value["records"]) <= BOUNDARY["documents"]
    ):
        raise ValueError("Invalid reviewed release manifest")
    examples = value.setdefault("examples", [])
    if type(examples) is not list or len(examples) > 24:
        raise ValueError("Invalid reviewed guide")
    for item in examples:
        if (
            type(item) is not dict
            or item.keys() != {"dataset", "label", "question", "kind", "requires"}
            or item["dataset"] not in {WIX, TECH, LIBERTY, MQ}
            or not _label(item["label"])
            or not _label(item["question"])
            or item["kind"] not in {"", "Two sources"}
            or not _list(item["requires"])
            or not item["requires"]
            or not all(is_slug(key) for key in item["requires"])
        ):
            raise ValueError("Invalid reviewed guide entry")
    return value


def _reviewed_text(root_fd, row):
    text = _normalize(read_utf8(root_fd, row["path"]))
    if _sha(text) != row["sha256"] or not text.strip() or screen(text) or _CHAT.search(text):
        raise ValueError("Reviewed summary failed hash or safety verification")
    return text


def _scope_words(text):
    return terms(text) - {"how", "what", "does", "install", "using", "help", "check"}


class LocalScope:
    """Use authorized product and topic metadata as a local egress admission signal."""

    def __init__(self, records):
        self.features = tuple(
            (_scope_words(row["product"]), _scope_words(" ".join(row["topics"])))
            for row in records
            if row["visibility"] == "public" and row["dataset"] != "synthetic"
        )

    def in_scope(self, question):
        if not 1 <= len(question) <= BOUNDARY["question_chars"] or screen(question):
            return False
        clauses = [
            _scope_words(piece)
            for piece in re.split(
                r"(?<=[?!])\s+|[\r\n]+|\band\s+(?=(?:also\s+)?(?:tell|write|calculate)\b)",
                question,
                flags=re.I,
            )
            if piece.strip()
        ]
        return bool(clauses) and all(
            any(
                len(clause & topics) >= 2 or (clause & products and clause & topics)
                for products, topics in self.features
            )
            for clause in clauses
        )


def _guide(records, examples):
    output = []
    default = PortfolioGuide().scenarios
    families = (((WIX,), "Wix"), ((TECH, LIBERTY, MQ), "IBM"))
    for (datasets, family), intro in zip(families, default, strict=True):
        rows = [
            row for row in records if row["dataset"] in datasets and row["visibility"] == "public"
        ]
        if not rows:
            continue
        if any(row["dataset"] == LIBERTY for row in rows):
            family += " and Open Liberty"
        if any(row["dataset"] == MQ for row in rows):
            family = "IBM Atlas and MQ"
        counts = Counter(topic for row in rows for topic in row["topics"])
        available = {row["document_id"] for row in rows}
        questions = [
            {key: item[key] for key in ("label", "question", "kind")}
            for item in examples
            if item["dataset"] in datasets and available.issuperset(item["requires"])
        ]
        output.append(
            {
                **intro,
                "description": f"{len(rows)} reviewed {family} support notes. Ask about a listed topic or try an example.",
                "topics": [
                    topic
                    for topic, _ in sorted(counts.items(), key=lambda match: (-match[1], match[0]))[
                        :8
                    ]
                ],
                "questions": questions,
            }
        )
    return output


class ScaleRelease:
    compact_comparison_context = False

    def __init__(self, root):
        self.root = root.resolve()
        self.review = _read_review(self.root / "review.json")
        self.records = self.review["records"]
        for row in self.records:
            _validate_record(row)
        self.by_id = {row["document_id"]: row for row in self.records}
        self.products = {key: row["product"] for key, row in self.by_id.items()}
        self.scenarios = _guide(self.records, self.review["examples"])
        self.scope = LocalScope(self.records)
        self.outbound_scope = LocalScope(
            [row for row in self.records if row["provider_review"] is not None]
        )
        self.revision = "scale-" + digest(self.review)[:20]
        from .corpus import _prepare
        from .ingest import open_manifest

        with open_manifest(self.root) as (root_fd, revision, manifest):
            entries = {row["document_id"]: row for row in manifest}
            if (
                revision != self.revision
                or len(self.by_id) != len(self.records)
                or entries.keys() != self.by_id.keys()
            ):
                raise ValueError("Manifest does not match the reviewed release")
            self.chunk_documents = {}
            documents = []
            for key, row in self.by_id.items():
                if entries[key] != _manifest_entry(row):
                    raise ValueError("Indexed metadata does not match the reviewed release")
                _reviewed_text(root_fd, row)
                entry = entries[key]
                visibility = canonical_json(entry["visibility"])
                for chunk in _prepare(root_fd, entry)[3]:
                    self.chunk_documents[chunk["chunk_id"]] = key
                    documents.append(
                        DocumentEmbeddingInput(chunk["chunk_id"], visibility, chunk["text"])
                    )
            self.inputs = frozenset(documents)
        self.outbound_inputs = frozenset(
            item
            for item in documents
            if self.by_id[self.chunk_documents[item.chunk_id]]["provider_review"] is not None
        )

    def verify_index(self, store, embedding):
        from .retrieval import IndexUnavailable

        build = store.current_build(embedding)
        if store.index_document_inputs() != self.inputs or store.current_build(embedding) != build:
            raise IndexUnavailable("Index does not match the reviewed portfolio release")
        return build

    def generate(self, request, rows):
        return generate_passages(request, rows, exact_identifiers=True, products=self.products)

    def order_context(self, question, rows):
        covered = select(question, rows, exact_identifiers=True, products=self.products)
        if self.compact_comparison_context and len(covered) > 1 and compares_alternatives(question):
            return covered
        prioritized = {row["evidence_id"] for row in covered}
        return [*covered, *(row for row in rows if row["evidence_id"] not in prioritized)]

    def source_notices(self):
        base = (CORPUS / "data-notices.txt").read_text(encoding="utf-8")
        if any(row["revision"] == WIX_UPSTREAM for row in self.records):
            base += "\n\n" + _WIX_NOTICE
        if any(row["dataset"] == LIBERTY for row in self.records):
            base += (
                "\n\nOpen Liberty documentation\n"
                "Open Liberty project contributors, including IBM Corporation, as each source indicates.\n"
                "This collection reproduces selected unmodified text passages under CC BY-ND 4.0.\n"
                "https://creativecommons.org/licenses/by-nd/4.0/\n"
                f"https://github.com/OpenLiberty/docs/blob/{LIBERTY_COMMIT}/LICENSE\n"
            )
        if any(row["dataset"] == MQ for row in self.records):
            base += (
                "\n\nIBM MQ container documentation\n"
                "IBM MQ container documentation contributors. Original EKA factual summaries.\n"
                "Apache License 2.0. The full license text appears above.\n"
                f"https://github.com/ibm-messaging/mq-container/blob/{MQ_COMMIT}/LICENSE\n"
            )
        sources = "\n".join(
            " — ".join(
                filter(
                    None,
                    (
                        row["document_id"],
                        row["representation"],
                        row.get("attribution"),
                        row["source_url"],
                    ),
                )
            )
            for row in self.records
            if row["dataset"] != "synthetic"
        )
        return f"{base}\n\nSources in this reviewed release\n{sources}\n"

    def embedding_plan(self):
        reviewed = sorted(self.outbound_inputs, key=lambda item: item.chunk_id)
        tokens = 0
        maximum = 0
        for item in reviewed:
            _, payload = _request_payload(
                EmbeddingRequest(
                    PROFILE.name, "RETRIEVAL_DOCUMENT", PROFILE.dimension, (item.text,)
                ),
                embedding_profile=PROFILE,
            )
            bound = token_reserve(json.dumps(payload, separators=(",", ":")))
            tokens += bound
            maximum = max(maximum, bound)
        return {
            "release_sha256": digest(self.review),
            "local_documents": len(self.records),
            "local_chunks": len(self.inputs),
            "candidate_outbound_embeddings": len(reviewed),
            "candidate_outbound_sha256": digest(
                [
                    [item.chunk_id, _sha(item.text), self.chunk_documents[item.chunk_id]]
                    for item in reviewed
                ]
            ),
            "input_token_reservation": tokens,
            "maximum_document_input_reservation": maximum,
            "embedding_reservation_usd": cost(tokens, 0) / 1_000_000_000,
            "embedding_model": PROFILE.name,
            "embedding_dimension": PROFILE.dimension,
            "embedding_task": "RETRIEVAL_DOCUMENT",
            "existing_cumulative_cap_usd": CAP_NANO_USD / 1_000_000_000,
            "external_dispatch": "requires a separately bound campaign allowance",
        }


def _manifest_entry(row):
    return {
        "tenant_id": "harbor-lab",
        "document_id": row["document_id"],
        "path": row["path"],
        "title": row["title"],
        "source_label": row["dataset"],
        "firmware": [],
        "state": "active",
        "visibility": (
            {"scope": "tenant"}
            if row["visibility"] == "public"
            else {"scope": "groups", "groups": ["network-oncall"]}
        ),
    }


def estimate_embedding(documents, chunks_per_document, passage_bytes):
    if not (
        1 <= documents <= BOUNDARY["documents"]
        and 1 <= chunks_per_document <= 10
        and 1 <= passage_bytes <= 4000
    ):
        raise ValueError("Estimate inputs are outside the portfolio planning range")
    _, payload = _request_payload(
        EmbeddingRequest(
            PROFILE.name, "RETRIEVAL_DOCUMENT", PROFILE.dimension, ("x" * passage_bytes,)
        ),
        embedding_profile=PROFILE,
    )
    calls = documents * chunks_per_document
    reserved = calls * token_reserve(json.dumps(payload, separators=(",", ":")))
    return {
        "assumed_documents": documents,
        "assumed_chunks_per_document": chunks_per_document,
        "assumed_ascii_passage_bytes": passage_bytes,
        "document_embedding_calls_before_reuse_or_retries": calls,
        "embedding_input_reservation": reserved,
        "embedding_reservation_usd": cost(reserved, 0) / 1_000_000_000,
        "potential_output_hold_per_generation_usd_before_input": cost(
            0, MAX_MODEL_OUTPUT + MAX_OUTPUT_TOKENS
        )
        / 1_000_000_000,
    }


def build_release(review, source, output, *, reuse=None):
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a fresh versioned release directory")
    embedding = OfflineEmbedding()
    approved = _read_review(review)
    rows = sorted(approved["records"], key=lambda row: row["document_id"])
    reviewed = set()
    identities = set()
    for row in rows:
        _validate_record(row)
        identity = (row["dataset"], row["source_id"])
        if identity in identities:
            raise ValueError("Duplicate reviewed source identity")
        identities.add(identity)
    with TemporaryDirectory(prefix=".eka-scale-", dir=output.parent) as workspace:
        staging = Path(workspace) / "snapshot"
        staging.mkdir(mode=0o700)
        approved["records"] = rows
        with directory(source.resolve().parts[1:]) as source_fd:
            for row in rows:
                text = _reviewed_text(source_fd, row)
                fingerprint = _sha(" ".join(unicodedata.normalize("NFKC", text).casefold().split()))
                if fingerprint in reviewed:
                    raise ValueError("Duplicate reviewed document body")
                reviewed.add(fingerprint)
                row["path"] = f"docs/{row['document_id']}.md"
                destination = staging / row["path"]
                destination.parent.mkdir(exist_ok=True)
                destination.write_text(text, encoding="utf-8")
        manifest = {
            "revision": "scale-" + digest(approved)[:20],
            "documents": [_manifest_entry(row) for row in rows],
        }
        for name, data in (("manifest.json", manifest), ("review.json", approved)):
            (staging / name).write_text(canonical_json(data) + "\n", encoding="utf-8")
        release = ScaleRelease(staging)
        with VectorStore(staging / "index.db") as store:
            generation = store.publish(staging, expected_generation=0)
            if reuse is None:
                store.build_index(embedding, expected_generation=generation)
            else:
                previous = ScaleRelease(reuse)
                with VectorStore(previous.root / "index.db", read_only=True) as prior:
                    previous.verify_index(prior, embedding)
                    store.build_index(embedding, expected_generation=generation, reuse_from=prior)
            release.verify_index(store, embedding)
        (staging / "data-notices.txt").write_text(release.source_notices(), encoding="utf-8")
        staging.rename(output)
    return ScaleRelease(output).embedding_plan()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("review", type=Path)
    build.add_argument("source", type=Path)
    build.add_argument("output", type=Path)
    build.add_argument("--reuse", type=Path)
    plan = commands.add_parser("plan")
    plan.add_argument("release", type=Path)
    estimate = commands.add_parser("estimate")
    estimate.add_argument("--documents", type=int, default=500)
    estimate.add_argument("--chunks-per-document", type=int, default=2)
    estimate.add_argument("--passage-bytes", type=int, default=800)
    serve = commands.add_parser("serve")
    serve.add_argument("release", type=Path)
    serve.add_argument("--port", type=int, default=8076)
    args = parser.parse_args()
    try:
        if args.command == "build":
            result = build_release(args.review, args.source, args.output, reuse=args.reuse)
        elif args.command == "plan":
            result = ScaleRelease(args.release).embedding_plan()
        elif args.command == "estimate":
            result = estimate_embedding(
                args.documents, args.chunks_per_document, args.passage_bytes
            )
        else:
            import uvicorn

            from .api import DemoConfig, create_app

            if not 1024 <= args.port <= 65535:
                raise ValueError("Choose an unprivileged local port")
            config = DemoConfig(
                "demo",
                args.release / "index.db",
                ROLE,
                token_urlsafe(32),
                browser_sessions=True,
                portfolio=True,
                portfolio_release=args.release,
            )
            uvicorn.run(
                create_app(config),
                host="127.0.0.1",
                port=args.port,
                proxy_headers=False,
                access_log=False,
            )
            return
        print(json.dumps(result, sort_keys=True))
    except KeyError, OSError, RuntimeError, TypeError, ValueError:
        parser.error("Reviewed release, source data, or index could not be verified")


if __name__ == "__main__":
    main()
