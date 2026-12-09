# Quality gates

Use the exact Python patch in `.python-version` and uv version in
`pyproject.toml`. In a sandbox sharing its checkout with macOS, put the Linux
environment outside the mount, for example with
`UV_PROJECT_ENVIRONMENT=/tmp/eka-p09/venv`.

~~~sh
uv lock --check
uv sync --locked
uv run --locked ruff format --check .
uv run --locked ruff check .
~~~

Review all locked runtime and development pins against a current advisory
source when resolving or refreshing the lock. Record the tool version and
results in [project state](PROJECT-STATE.md).

The [Readiness workflow](.github/workflows/readiness.yml) checks the lock,
installation, Ruff formatting and lint, and Gitleaks on Linux x64. For local
Gitleaks 8.30.1 scans, use the built-in rules and redact findings.

~~~sh
gitleaks dir --redact=100 --no-banner <EKA-working-tree>
gitleaks git --redact=100 --no-banner --log-opts="--all" .
~~~

In a shared checkout, scan a temporary copy of the EKA working files if
host-only metadata is also mounted. Keep the synthetic detection fixture
outside the repository.

The P0.9 scratch build verifies the existing Docker build route. During EKA 1,
enable `uv run --locked pytest`, offline evaluation and application container
gates as entry points land. An empty pytest suite exits 5. Application
container gates cover the pinned base image, build, non-root execution,
health, restart and persistence. See [evaluation](docs/EVALUATION.md).
