# Enterprise Knowledge Assistant

EKA helps support engineers answer technical questions with evidence they can inspect.

**[Open the browser demo](https://jonnohuang.github.io/enterprise-knowledge-assistant/)** · Static replay of recorded synthetic results.

## Quick Start

From the checkout on macOS or Linux:

```sh
./scripts/start-demo.sh
```

The offline demo builds its sample index and opens a browser. If uv needs
setup, accept the prompt for an isolated, pinned copy. For noninteractive
setup, add `--prepare-toolchain`. The launcher uses port 8000 when available
and picks a free port otherwise. Use `--port` to require a specific port.
Stop with `./scripts/stop-demo.sh`. Windows users can try the Linux path in WSL2.

**Hosted with your own Gemini key.** Export `GEMINI_API_KEY` or copy
[`.env.example`](.env.example) to `.env` and fill in the key. Run
`./scripts/start-demo.sh --hosted`. The first launch embeds the included
training-timer sample. Compatible indexes are reused. Stop with
`./scripts/stop-demo.sh`. See [hosted settings](docs/HOSTED-DEVELOPMENT.md#public-hosted-demo).

**Existing owner sandbox.** On the Mac with `eka-dev`, use
`./scripts/start-demo.sh --sandbox` and `./scripts/stop-demo.sh --sandbox`.
The launcher reuses the sandbox's hosted index and credential and checks
the forwarded UI through Mac localhost.

## Project guides

- [Specification and architecture](docs/SPECIFICATION.md)
- [Static replay build and publication](docs/PAGES-PREVIEW.md)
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
