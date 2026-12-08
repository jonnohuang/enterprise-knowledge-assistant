# Quality gates

At P0.9 verify the approved Python 3.12 patch and uv version in the isolated sandbox, resolve and review dependencies and advisories, then commit the verified uv.lock and exact runtime pin. Record tool versions and supported Linux architectures. Confirm the following lock commands against that installed uv. The starter itself contains no executable application or tests.

~~~sh
uv lock --check
uv sync --locked
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked pytest
~~~

P0.9 verifies sandbox isolation, scoped credentials, exact runtime/toolchain, reviewed lock, clean locked installation, scanner operation, credential-free CI bootstrap and an authorized Docker build path. During EKA 1, application pytest, offline evaluation and actual application Docker smoke become mandatory as their entry points land. An empty pytest suite cannot pass. Enable formatting and lint gates as source lands. Set up a reviewed scanner at P0.8 and scan both the working tree and imported history where applicable. Use a synthetic detection smoke fixture outside the repository and exclude only reviewed false positives. Add dependency advisory checks and Docker build, non-root execution, health, restart and volume smoke gates when there is an application entry point. Store measured results with tool and config versions. See [evaluation](docs/EVALUATION.md).
