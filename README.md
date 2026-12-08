# Enterprise Knowledge Assistant

EKA helps support engineers answer technical questions with evidence they can inspect. This specification starter defines the scope and operating rules for implementation after EAEP Phase 0.

- [Specification and architecture](docs/SPECIFICATION.md)
- [HTTP and EWA contract](docs/CONTRACTS.md)
- [Evaluation and acceptance](docs/EVALUATION.md)
- [Security requirements](docs/SECURITY.md)
- [Design decisions](docs/DECISIONS.md) and [milestones](docs/ROADMAP.md)
- [Application state](PROJECT-STATE.md), [agent instructions](AGENTS.md), [quality gates](QUALITY-GATES.md) and [completion checklist](COMPLETION.md)
- Task guides for [implementation](skills/implement-feature/SKILL.md), [review](skills/review-changes/SKILL.md) and [knowledge maintenance](skills/update-project-knowledge/SKILL.md)
- [Optional memory integration](CLAUDE-MEM.md)

After authorized P0.8 import and P0.9 readiness, first implement the offline vertical slice. Intended layout uses `src/eka/`, `tests/`, `evals/` and `data/synthetic/` when populated. The starter includes tool configuration, example settings and ignore safeguards. See the gates for dependency resolution, Docker and CI sequencing.
