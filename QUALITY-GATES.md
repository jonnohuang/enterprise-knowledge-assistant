# Quality gates

## D1–D6 Gate 2 engineering evidence

Apply the existing architecture, identity, exact rendered-wire and synchronized admission guards under [EAEP 7853711628](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7853711628). Exercise the installed dependency lock through the normal authenticated browser and bearer HTTP v1 routes in credential-free denied-egress recording. Show one embedding, one synthesis and one verification at most per eligible query, no retries, and separate reservation, start and settlement counts. Cover invalid identities and anchors, irrelevant or inapplicable claims, compound partials, self-service guidance, input safety, revocation, deadline and wire overflow. Record which browser details were measured. Gate 2 inspects the actual source and execution. Gate 3 and A-05 remain required for formal semantic acceptance or release.

## R21 recovery gates

- **A:** Establish canonical architecture and governance, verify the public mapping and rubrics with the exact final overlay, record the approved pre-C A-05 amendment in aligned canonical authority and actual Project Instructions, and obtain sufficient focused IEA disposition. Obtain separate implementation and installation authorization before B. Native execution belongs to B.
- **B:** Keep existing essential locked dependencies, Ruff, tests, deterministic regression, browser/container, applicable CI and redacted scan gates. In both normal surfaces prove real framework L2/L3/L4 execution and negative legacy invocation. Prove A-01 canonical identity, fusion and policy-only postprocessing. Prove A-02 actual rendered-frame/provider-wire round trip, structured schema, authorized span integrity and fail-closed overflow. Prove A-03 consent/grant/revocation races, reserved/admitted/wire/settlement semantics, quota, deadlines and counters with real controls under denied egress. Verify cold start, evidence reopening, tamper rejection, late-response suppression and historical ledger preservation. Record unavailable checks separately. Follow the [architecture and scope](ARCHITECTURE.md).
- **C:** Verify restricted independent custody and freeze the exact private cohort and manifest under the [architecture safeguards](ARCHITECTURE.md#freeze-checkpoints-and-authorization) before semantic evaluation, release or promotion. Use the [historical and strict rubrics](docs/design/eka4-checkpoint-a-r21-closure/REGRESSION-RUBRICS.md) and [final overlay](docs/design/eka4-checkpoint-a-r21-closure/EKA-R21-PUBLIC-FREEZE-OVERLAY-v1.json), the frozen private rubric and all R21 floors. Score immutable first attempts. Any material unsupported claim, materially wrong applicability, unauthorized disclosure, invalid citation or security/contract violation blocks acceptance regardless of aggregate. Keep technical acceptance, independent assurance, owner acceptance and release/deployment separate. Require hosted authorization, reconciled rights, retention, ledger and headroom before any C dispatch.

The setup commands below are reference procedures. Current [checkpoint authority](PROJECT-STATE.md) governs whether dependency installation or execution is permitted.

## Toolchain setup

Run these commands from the repository root. EKA pins standard CPython 3.14.10
and uv 0.13.13. Keep each platform's managed Python, cache and virtual
environment outside the shared checkout.

On macOS ARM64, install the checksum-verified uv archive into an EKA-specific
directory. These commands use the pinned binary by absolute path.

~~~sh
eka_tools="$HOME/Library/Application Support/EKA/toolchain"
mkdir -p "$eka_tools"
(
  set -eu
  cd "$eka_tools"
  archive=uv-aarch64-apple-darwin.tar.gz
  curl -fLSs -o "$archive" "https://github.com/astral-sh/uv/releases/download/0.13.13/$archive"
  printf '%s  %s\n' 9e859ab62a9ad9a37ad8f33bb6982fd1529f1d6cd166355b77eb30fec703a5e5 "$archive" |
    shasum -a 256 -c -
  tar -xzf "$archive" uv-aarch64-apple-darwin/uv
)
~~~

After the checksum and extraction succeed, run the following in the same shell.

~~~sh
eka_uv="$eka_tools/uv-aarch64-apple-darwin/uv"
export UV_CACHE_DIR="$eka_tools/cache"
export UV_PYTHON_INSTALL_DIR="$eka_tools/python"
export UV_PROJECT_ENVIRONMENT="$eka_tools/venv-macos-arm64"
export UV_MANAGED_PYTHON=1
"$eka_uv" --version
"$eka_uv" python install --no-bin 3.14.10
"$eka_uv" lock --check
"$eka_uv" sync --locked
"$eka_uv" run --locked python --version
~~~

In the Linux sandbox, use the preinstalled uv 0.13.13 and EKA-specific storage
in the sandbox home directory. The environment path includes the Linux architecture.

~~~sh
eka_tools="$HOME/.local/share/eka/toolchain"
export UV_CACHE_DIR="$eka_tools/cache"
export UV_PYTHON_INSTALL_DIR="$eka_tools/python"
export UV_PROJECT_ENVIRONMENT="$eka_tools/venv-linux-$(uname -m)"
export UV_MANAGED_PYTHON=1
uv --version
uv python install --no-bin 3.14.10
uv lock --check
uv sync --locked
uv run --locked python --version
~~~

## Verification

Use the pinned uv executable for the gates below (`"$eka_uv"` on macOS).

~~~sh
uv lock --check
uv sync --locked
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked pytest
uv run --locked python -m src.eka.evaluate --check
uv run --locked python -m src.eka.evaluate_v2 --check
~~~

Review all locked runtime and development pins against a current advisory
source when resolving or refreshing the lock. Record the tool version and
results in [project state](PROJECT-STATE.md).

The [Readiness workflow](.github/workflows/readiness.yml) checks the lock,
installation, Ruff formatting and lint, application pytest, deterministic offline evaluation and Gitleaks on Linux x64. For local
Gitleaks 8.30.1 scans, use the built-in rules and redact findings.

~~~sh
gitleaks dir --redact=100 --no-banner <EKA-working-tree>
gitleaks git --redact=100 --no-banner --log-opts="--all" .
~~~

In a shared checkout, scan a temporary copy of the EKA working files if
host-only metadata is also mounted. Keep the synthetic detection fixture
outside the repository.

The application image and smoke run through the approved Docker route.
They verify non-root startup, liveness, readiness, query, evidence,
restart, persistence and shutdown. See the commands and browser handoff
in the [offline acceptance guide](docs/OFFLINE-ACCEPTANCE.md).

The [Offline container acceptance workflow](.github/workflows/offline-container.yml)
runs the same scripts on a native Ubuntu x64 runner when dispatched on
`main` or a scoped `codex/eka-2-*` branch, or when a container input changes
on one of those branches. The EKA 4 release candidate branch also runs the
container gate. The Readiness workflow checks the portable recorded demo
in Linux Chromium and Windows Chrome. The container gate uses a single
ten-minute job with read-only repository permissions, pinned actions and
no dependency cache or image publication.
