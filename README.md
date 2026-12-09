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
  artifact. Persistent publication and query-time authorization are later
  increments.
