# EKA project state

Starter release 1.0.1 · EAEP checkpoint `2026-12-08-P09-R13`

EAEP Cloud Chat accepted the CPython 3.12.16 readiness baseline at
[1e18a7b5fa54035cc1b5260c93f3b951802739a2](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/1e18a7b5fa54035cc1b5260c93f3b951802739a2),
including both GitHub Actions jobs. The alignment below adds the selected
cross-platform toolchain requirement while Phase 0 remains open.

| Gate | Evidence |
| --- | --- |
| Toolchain and lock | Standard CPython 3.14.10 and uv 0.13.13. The uv catalog lists 3.14.10 as the newest standard build for macOS ARM64, Linux ARM64 and Linux x64. The 21 PyPI package versions and sources are unchanged. The lock uses Python 3.14 Pydantic Core wheels and drops Starlette's redundant typing-extensions edge for this Python range. See the [setup commands](QUALITY-GATES.md#toolchain-setup) for separate platform-local environments. |
| Installation and smoke | A clean locked installation and package consistency check passed natively in Linux ARM64 under the sandbox user's `.local/share/eka/toolchain` directory. The temporary FastAPI ASGI request returned HTTP 200 and validated Pydantic JSON, OpenAPI generation, Uvicorn h11 configuration and pytest import. Hash-verified wheel installations passed for macOS ARM64 and Linux x64 using uv target directories in the sandbox. Native macOS execution remains unverified. |
| Dependencies and advisories | pip-audit 2.10.1 queried PyPI for all 21 exact registry pins. No known vulnerabilities were reported. Public metadata for OpenAI 3.66.0, Anthropic 2.18.0 and google-genai 3.8.0 declares Python 3.14 support and permits the current overlapping EKA pins. Review the full SDK dependency graph and wheels when choosing an adapter. No SDK was installed. [OpenAI](https://pypi.org/project/openai/3.66.0/) · [Anthropic](https://pypi.org/project/anthropic/2.18.0/) · [Google Gen AI](https://pypi.org/project/google-genai/3.8.0/) |
| Quality and CI | Ruff 0.17.6 formatting and lint passed with the `py314` target. Application pytest remains deferred because the starter has no tests. The [Readiness workflow](.github/workflows/readiness.yml) uses the repository's updated Python pin and runs locked quality checks and redacted scans on Ubuntu x64. Follow alignment results in [Actions](https://github.com/jonnohuang/enterprise-knowledge-assistant/actions/workflows/readiness.yml). |
| Secret scanning | Gitleaks 8.30.1 with the built-in rules, verified against the official release SHA-256. The redacted EKA working-tree and Git-history scans reported zero findings. A synthetic fixture outside the repository produced one finding and exit 1. |
| Accepted 3.12 Docker route | Existing Docker Engine 29.10.1 and Buildx 0.39.1 built a local `linux/arm64` scratch image from a temporary context containing only the Dockerfile, project manifest and lock. The build used `--network none` with no additional mounts, privileges or credentials. Local image ID `sha256:4d2c66e3e6089035f9dbc9702343f389540d56f6adb27b9f78d2c94a710183dc`. |

Application pytest, offline evaluation, continuous dependency advisory checks
and application Docker build, base image review, non-root execution, health,
restart and persistence checks are deferred until the EKA 1 entry points land.
EAEP accepted the
`e5b98a1efe699ce53142b715ed2a1142ae523a12` toolchain baseline on Linux ARM64,
hosted Linux x64 CI and native macOS ARM64. The earlier macOS status in this
record describes the alignment run before that acceptance.

For P0.9, `eka-dev` has Claude-mem 17.2.5, the verified frozen Bun plugin
dependencies, and a marketplace installation built with the recovered lock
using `npm ci`. Installed marketplace package versions matched that lock.
The official Tree-sitter CLI 0.26.9 passed integrity and version checks.
The credential-free worker reported HTTP 200, version 17.2.5, and an
IPv4 loopback listener on unpublished port 37777 during initial validation.
Host Terminal confirmed credential provisioning. The seven hooks and static
MCP server are registered in the EKA checkout with scoped local Git
exclusions. The capture flag is enabled in the approved EKA instance.

Cloud Chat accepted hook-based capture without an explicit memory write
and cross-session MCP retrieval of observation `1` and summary `S1`.
The WAL-aware 17.2.5 snapshot and disposable SQLite restore both passed
integrity and owner-only permission checks and recovered both records.
The restore used neither credentials nor external inference. The worker
reported a configured schedule of 24 hours with seven backups retained
per the checked settings. Pending vendor onboarding leaves the accepted
EKA paths operational and defers optional Work View refresh.
See the [recovery evidence and runbook](CLAUDE-MEM.md#p09-capture-and-recovery-evidence).
Off-sandbox backup retention was outside the drill. Final EAEP Phase 0
governance closure remains open.

Next task after EAEP accepts the toolchain alignment and closes Phase 0 is the
[EKA 1 offline vertical slice](docs/ROADMAP.md), starting with the original
synthetic corpus and deterministic ingestion.
