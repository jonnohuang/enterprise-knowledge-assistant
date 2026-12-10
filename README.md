# Enterprise Knowledge Assistant

EKA helps support engineers answer technical questions with evidence they can inspect. The offline vertical slice starts with the operator corpus and deterministic ingestion.

## Quick Start on Mac

From the EKA checkout, with Docker Sandboxes and the existing `eka-dev` sandbox:

```sh
./scripts/start-demo.sh
```

Paste the printed demo token into Chrome, choose a sample question, and select
**Ask EKA**. The launcher checks the application through Mac localhost before
opening [EKA](http://127.0.0.1:8000).

```sh
./scripts/stop-demo.sh
```

The stop command removes forwarding created by Quick Start and leaves any
pre-existing mapping available. For an offline run outside Quick Start, see
[local development](docs/LOCAL-DEVELOPMENT.md#offline-http-and-evidence-ui).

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
