# Enterprise Knowledge Assistant

EKA helps support engineers answer technical questions with evidence they can inspect. The offline vertical slice starts with the operator corpus and deterministic ingestion.

## Quick Start

On macOS or Linux, install [uv](https://docs.astral.sh/uv/getting-started/installation/)
at the repo's pinned version (0.13.13), then run from the checkout:

```sh
./scripts/start-demo.sh
```

The default offline demo builds its sample index on first launch. Open
[localhost:8000](http://127.0.0.1:8000) and choose a sample question. Try the
escalation question as a support operator and as an escalation operator.
Stop with `./scripts/stop-demo.sh`. Use `--port 8001` if port 8000 is busy.
On Windows, follow the Linux steps in WSL2. Native Windows is deferred.

**Hosted with your own Gemini key.** Export `GEMINI_API_KEY` or copy
[`.env.example`](.env.example) to `.env` and fill in the key. Run
`./scripts/start-demo.sh --hosted`. The first launch embeds the included
training-timer sample. Compatible indexes are reused. Stop with
`./scripts/stop-demo.sh`. See [hosted settings](docs/HOSTED-DEVELOPMENT.md#public-hosted-demo).

**Existing owner sandbox.** On the Mac with `eka-dev`, use
`./scripts/start-demo.sh --sandbox` and `./scripts/stop-demo.sh --sandbox`.
The launcher reuses the sandbox's hosted index and credential and checks
the forwarded UI through Mac localhost.

**Static browser preview.** Run the recorded, interactive demo locally using
the [preview instructions](docs/PAGES-PREVIEW.md). It replays checked-in
synthetic results and is ready for GitHub Pages review.

## Project guides

- [Specification and architecture](docs/SPECIFICATION.md)
- [HTTP and EWA contract](docs/CONTRACTS.md)
- [Evaluation and acceptance](docs/EVALUATION.md)
- [Security requirements](docs/SECURITY.md)
- [Design decisions](docs/DECISIONS.md) and [milestones](docs/ROADMAP.md)
- [Application state](PROJECT-STATE.md), [agent instructions](AGENTS.md), [quality gates](QUALITY-GATES.md) and [completion checklist](COMPLETION.md)
- Task guides for [implementation](skills/implement-feature/SKILL.md), [review](skills/review-changes/SKILL.md) and [knowledge maintenance](skills/update-project-knowledge/SKILL.md)
- [Optional memory integration](CLAUDE-MEM.md)

## EKA 1 acceptance

The [offline acceptance and demonstration guide](docs/OFFLINE-ACCEPTANCE.md)
has the versioned evaluation, container build and smoke commands, and the
host browser acceptance steps.

## Hosted synthetic development

The [hosted development guide](docs/HOSTED-DEVELOPMENT.md) covers the
Gemini-backed browser demo, model comparison, and resumable evaluation
against the existing synthetic index.
