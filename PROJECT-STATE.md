# EKA project state

Starter release 1.0.1 · EAEP checkpoint `2026-12-08-P09-R13`

P0.9 engineering readiness is pending EAEP Cloud Chat acceptance. The
`eka-dev` sandbox ran on Linux ARM64 with the EKA repository mounted via
virtiofs. Starting local and remote HEAD were
`f8b24123abaca0259d285f667b705b2e1b15bd94`.

| Gate | Evidence |
| --- | --- |
| Toolchain and lock | CPython 3.12.16 and uv 0.13.13. The Python patch is pinned in `.python-version` and uv in `pyproject.toml`. Managed Python, cache and the Linux virtual environment lived under `/tmp/eka-p09` in the sandbox. `uv lock --check` and a clean `uv sync --locked` passed. The lock includes 21 PyPI distributions plus the virtual project, with 20 distributions installed on Linux. Direct pins are FastAPI 0.166.0, Uvicorn 0.56.0, pytest 9.2.0 and Ruff 0.17.6. |
| Dependencies and advisories | Reviewed the universal dependency tree, PyPI registry sources, artifact hashes and platform markers. pip-audit 2.10.1 queried the PyPI advisory service for all 21 exact registry pins using `pip-audit --requirement <pins> --no-deps --disable-pip --strict`. No known vulnerabilities were reported. No exceptions were applied. This is a point-in-time result. |
| Quality and CI | `uv run --locked ruff format --check .` and `uv run --locked ruff check .` passed. Pytest collected zero tests and exited 5. The [Readiness workflow](.github/workflows/readiness.yml) runs locked quality checks and redacted scans on Ubuntu x64 with read-only repository permissions and no project secrets. See the [Actions runs](https://github.com/jonnohuang/enterprise-knowledge-assistant/actions/workflows/readiness.yml) for hosted results. |
| Secret scanning | Gitleaks 8.30.1 with the built-in rules, verified against the official release SHA-256. The redacted EKA working-tree and Git-history scans reported zero findings. A synthetic fixture outside the repository produced one finding and exit 1. |
| Docker route | Existing Docker Engine 29.10.1 and Buildx 0.39.1 built a local `linux/arm64` scratch image from a temporary context containing only the Dockerfile, project manifest and lock. The build used `--network none` with no additional mounts, privileges or credentials. Local image ID `sha256:4d2c66e3e6089035f9dbc9702343f389540d56f6adb27b9f78d2c94a710183dc`. |

Application pytest, offline evaluation, continuous dependency advisory checks
and application Docker build, base image review, non-root execution, health,
restart and persistence checks are deferred until the EKA 1 entry points land.
External automatic memory capture remains disabled. Recovery of the reviewed
nonsecret Claude-mem configuration is separate from readiness.

Next task after EAEP accepts P0.9 and closes Phase 0 is the
[EKA 1 offline vertical slice](docs/ROADMAP.md), starting with the original
synthetic corpus and deterministic ingestion.
