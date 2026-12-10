# Enterprise Knowledge Assistant

EKA helps support engineers answer technical questions with evidence they can inspect. The offline vertical slice starts with the operator corpus and deterministic ingestion.

- [Specification and architecture](docs/SPECIFICATION.md)
- [HTTP and EWA contract](docs/CONTRACTS.md)
- [Evaluation and acceptance](docs/EVALUATION.md)
- [Security requirements](docs/SECURITY.md)
- [Design decisions](docs/DECISIONS.md) and [milestones](docs/ROADMAP.md)
- [Application state](PROJECT-STATE.md), [agent instructions](AGENTS.md), [quality gates](QUALITY-GATES.md) and [completion checklist](COMPLETION.md)
- Task guides for [implementation](skills/implement-feature/SKILL.md), [review](skills/review-changes/SKILL.md) and [knowledge maintenance](skills/update-project-knowledge/SKILL.md)
- [Optional memory integration](CLAUDE-MEM.md)

## Offline ingestion

Run from the repository root with the [locked toolchain](QUALITY-GATES.md).

```sh
uv run --offline --locked python -m src.eka.ingest data/synthetic/ag-100
uv run --offline --locked pytest
```

The command emits one deterministic JSON snapshot to stdout on success.
Invalid inputs exit 1 with a diagnostic on stderr and empty stdout. The
snapshot includes restricted synthetic material. Run it as a trusted
operator and keep the output within that scope. Capture each run in a new
file if retaining a previous result.

- `data/synthetic/ag-100/` contains original, fictional Markdown and a
  trusted `manifest.json`. The explicit corpus root is operator supplied.
  The manifest enumerates files and assigns unique tenant/document pairs,
  source labels, firmware applicability and visibility. An empty firmware
  array means unrestricted applicability. Visibility is either
  `{"scope":"tenant"}` or `{"scope":"groups","groups":["group-id"]}`.
- `src/eka/ingest.py` checks manifest shape and every listed document,
  including superseded files. Only active documents produce chunks. Reads
  require UTF-8, regular files of at most 1 MiB, and relative Markdown
  paths within the root. Descriptor-relative opens reject symlink path
  components. This reader targets POSIX systems and expects a corpus that
  the operator holds fixed during a run.
- The parser recognizes ATX headings and fenced code blocks and preserves
  one-based, inclusive source line spans. It normalizes CRLF and CR to LF.
  It slices section text into at most 1,200 Unicode characters with up to
  150 characters of overlap within the section. Setext headings and full
  CommonMark container parsing are outside this parser's subset.
- Document IDs originate in the manifest. Version IDs hash normalized
  content and canonical metadata, including ACL, lifecycle state and source
  path. Chunk IDs bind the version to tenant, document, format version,
  heading path and ordinal. Manifest revision and entry order are outside
  the version hash. The hostile annotation is preserved as text.
- `tests/test_ingest.py` covers fixture ingestion, identity, provenance,
  chunk bounds and batch rejection. The snapshot is an offline operator
  artifact.

## Local SQLite corpus

The Python entry point is [CorpusStore](src/eka/corpus.py). Run the example
from the repository root with `uv run --offline --locked python`. It uses a
temporary SQLite file. For a persistent demo, use a file in a private
operator-owned directory outside the checkout and reopen that same file.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from src.eka.corpus import CorpusStore

with TemporaryDirectory() as local:
    db = Path(local) / "corpus.db"
    with CorpusStore(db) as store:
        generation = store.publish(
            Path("data/synthetic/ag-100"), expected_generation=store.generation
        )
        item = store.candidates("aster-operator")[0]
        assert store.evidence("aster-operator", item["evidence_id"]) == item
        assert store.evidence("partner-operator", item["evidence_id"]) is None

    with CorpusStore(db) as store:
        assert store.generation == generation
        store.delete("harbor-lab", item["document_id"], expected_generation=generation)
        assert store.evidence("aster-operator", item["evidence_id"]) is None
```

Use trusted operator code for writes and trusted server code to select the
synthetic account. The fixed accounts are `aster-operator` (Harbor Lab),
`aster-escalation` (Harbor Lab, `network-oncall`), and `partner-operator`
(Summit Lab). The account selector is an internal test/demo interface.
Never forward an account ID from a user request as authenticated identity.
See the [publication and evidence rules](docs/DECISIONS.md#eka-12-corpus-publication).

## Offline vector retrieval

[VectorStore](src/eka/retrieval.py) opens the same SQLite corpus file and adds
a persistent vector index. In a private demo database, publish and build from
trusted operator code. Resolve the synthetic account in trusted server code.

```python
from pathlib import Path

from src.eka.embeddings import OfflineEmbedding
from src.eka.retrieval import VectorStore

provider = OfflineEmbedding()
with VectorStore(Path("corpus.db")) as store:
    generation = store.publish(Path("data/synthetic/ag-100"), expected_generation=store.generation)
    store.build_index(provider, expected_generation=generation)
    hits = store.search("aster-operator", "E42", provider, firmware="2.3", top_k=5)
    if hits:
        assert store.indexed_evidence("aster-operator", hits[0]["evidence_id"])
```

Build again after an effective corpus change or an embedding profile change.
A stale or incompatible build raises `IndexUnavailable`. The offline
adapter hashes tokens to exercise the embedding contract and retrieval
wiring. Scores are internal, and the fake adapter provides no semantic
quality measurement. See the [index decision](docs/DECISIONS.md#eka-13-vector-index).

## Offline grounded generation

[QueryService](src/eka/query.py) combines authorized vector retrieval and
the scripted [OfflineGeneration](src/eka/generation.py) adapter. Run this
from the repository root with `uv run --offline --locked python`.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from src.eka.embeddings import OfflineEmbedding
from src.eka.generation import OfflineGeneration
from src.eka.query import QueryService
from src.eka.retrieval import VectorStore

with TemporaryDirectory() as local, VectorStore(Path(local) / "corpus.db") as store:
    embedding = OfflineEmbedding()
    generation = store.publish(Path("data/synthetic/ag-100"), expected_generation=store.generation)
    store.build_index(embedding, expected_generation=generation)
    query = QueryService(store, embedding, OfflineGeneration())
    result = query.query("aster-operator", "What does E42 mean?", firmware="2.3")
    print(result.status, result.claims, result.evidence)
    print(query.query("aster-operator", "What does E42 mean?").abstention_reason)
    print(query.query("aster-operator", "What is the warranty?").abstention_reason)
```

The first call returns an exact excerpt with its evidence ID and source
lines. The other two calls abstain with `ambiguous_firmware` and
`insufficient_evidence`. Accounts are selected by trusted server code.
Evidence locators use the HTTP contract's relative paths. The fake
covers a small scripted set of synthetic questions and passages. Exact
citation checks verify provenance. Semantic quality requires held-out
evaluation. See the [generation decision](docs/DECISIONS.md#eka-14-grounded-generation).

## Offline HTTP and evidence UI

Run these commands from the repository root with the [locked toolchain](QUALITY-GATES.md)
on the machine where you will open your browser. The operator build and the
HTTP server are separate commands.

```sh
eka_demo_dir="$(mktemp -d)"
export EKA_DATABASE="$eka_demo_dir/corpus.db"
uv run --offline --locked python -m src.eka.demo build data/synthetic/ag-100 "$EKA_DATABASE"

export EKA_MODE=demo EKA_DEMO_PRINCIPAL=aster-operator
export EKA_DEMO_TOKEN="$(uv run --offline --locked python -c 'import secrets; print(secrets.token_urlsafe(32))')"
printf 'Local demo token: %s\n' "$EKA_DEMO_TOKEN"
uv run --offline --locked python -m src.eka.demo serve
```

Open [the evidence desk](http://127.0.0.1:8000/) and paste the runtime token
into the demo token field. Ask **What does E42 mean?** with firmware **2.3**
and follow a citation. Omit firmware to see why EKA abstains. Ask
**What is the warranty?** to see the response when evidence is insufficient.
Stop the server with Ctrl-C, then unset the token. For a different synthetic
identity, select the account in the launching shell and generate a new token.
In a remote sandbox, run the HTTP checks from inside the sandbox. Run the
same demo locally for browser access.

Liveness and readiness are available at `/healthz` and `/readyz`. The OpenAPI
document is at `/openapi.json`. The query and evidence routes require the
runtime bearer token. The launcher binds IPv4 loopback and ignores forwarded
headers. See the [HTTP contract](docs/CONTRACTS.md) and
[offline runtime decision](docs/DECISIONS.md#eka-15-offline-http-and-evidence-ui)
for error behavior, authorization timing and operational limits.

## EKA 1 acceptance

The [offline acceptance and demonstration guide](docs/OFFLINE-ACCEPTANCE.md)
has the versioned evaluation, container build and smoke commands, and the
host browser acceptance steps.

## Hosted synthetic development

The [hosted development guide](docs/HOSTED-DEVELOPMENT.md) covers the
Gemini-backed browser demo, model comparison, and resumable evaluation
against the existing synthetic index.
