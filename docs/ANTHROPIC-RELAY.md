# EKA Anthropic relay preparation

The current checkpoint has external dispatch disabled. P2-B2 continues to
use Qwen for the opt-in browser. The Anthropic generator implements the same
structured generation interface and retains application-side schema
validation. No application entry point selects it. The preparation opens no
host or sandbox inference port and gives the sandbox no Anthropic route.

## Credential boundary

EKA's verified Gemini implementation is an application HTTP transport. For
Docker Sandboxes credentials, it sends an `sbx-cs-` placeholder in
`x-goog-api-key` through the configured Docker HTTPS proxy. Docker's custom
secret binding substitutes the actual credential at that boundary. The
available configuration and EKA code show sandbox, destination host and
header scoping. They provide no evidence of relay-process-only attribution,
body adjudication or reservation enforcement in that proxy. A sandbox
process with access to an eligible placeholder, endpoint and proxy could
submit a request without going through the EKA ledger. Keep Anthropic out of
`sbx secret` for `eka-dev` unless Docker's process-level binding and its
resistance to bypass are independently demonstrated. [Existing EKA Gemini transport](../src/eka/gemini_http.py) · [Docker credential usage in EKA](GEMINI-SMOKE.md#docker-sandbox-credential)

The inspected listener on sandbox port `18804` is the `socat` browser
bridge to P2-B2 loopback port `8000`. It passes the existing browser
protocol and has no Anthropic role. No separate host inference relay or
host secret ACL was verifiable from the sandbox. The prepared Mac entry
point therefore implements a one-shot relay process with no listener. It
uses an owner-only login Keychain item with an empty trusted-application
ACL. The real item is installed by the owner and is read only by an
authorized future relay invocation. Keep the login Keychain unmounted in
the sandbox. Preserve current Gemini egress restrictions and the separate
historical Gemini ledger. The preparation makes no Claude-Mem changes.
Process and listener checks in `eka-dev` observed the browser bridge and no
Claude-Mem worker or listener on its former port.

## Mac Terminal preparation

Run the following in the owner's **Mac Terminal**, outside Codex, any
sandbox shell, recording or clipboard automation. Use the existing
approved EKA macOS interpreter. The setup and refresh commands fetch the
preparation branch and copy only its two relay files into a fresh
owner-only host directory outside the checkout and build context.
The login Keychain may retain its existing mode, including `0644`.
The relay checks the canonical path, regular file type, owner and absence
of group or other write access. Item secrets remain encrypted and item
access still requires the owner prompt. Leave the Keychain's filesystem
permissions unchanged.

```sh
eka_repo="$HOME/Developer/portfolio/enterprise-knowledge-assistant"
eka_python="$HOME/Library/Application Support/EKA/toolchain/venv-macos-arm64/bin/python"
eka_branch=codex/eka-4-anthropic-relay-prep
eka_parent="$HOME/Library/Application Support/EKA Anthropic Relay"

test -x "$eka_python" || exit 1
git -C "$eka_repo" fetch origin "refs/heads/$eka_branch" || exit 1
eka_ref=$(git -C "$eka_repo" rev-parse --verify 'FETCH_HEAD^{commit}') || exit 1
umask 077
mkdir -p "$eka_parent" || exit 1
test "$(stat -f '%u:%Lp' "$eka_parent")" = "$(id -u):700" || exit 1
eka_source=$(mktemp -d "$eka_parent/prep.XXXXXX") || exit 1
git -C "$eka_repo" archive "$eka_ref" scripts/anthropic_relay.py src/eka/anthropic_messages.py |
  tar -xf - -C "$eka_source" || exit 1
test -f "$eka_source/scripts/anthropic_relay.py" || exit 1
test -f "$eka_source/src/eka/anthropic_messages.py" || exit 1
cd "$eka_source" || exit 1

eka_relay() {
  /usr/bin/env -i HOME="$HOME" PATH=/usr/bin:/bin \
    "$eka_python" -B -m scripts.anthropic_relay "$@"
}

eka_relay plan || exit 1
sbx exec eka-dev /bin/sh -c '
  test ! -e "$1" && test ! -e "$2"
' check "$HOME/Library/Keychains/login.keychain-db" "$eka_parent" || exit 1
eka_relay canary || exit 1
```

For the canary's Keychain read, verify macOS asks for approval. Choose
**Allow** for that one read. Keep **Always Allow** unselected. Stop before
installing the real credential if the prompt, the canary round trip, its
cleanup or the sandbox path checks fail. The canary generates and removes
a separate synthetic item and never connects to a provider. The sandbox
path check covers the expected Mac paths. Confirm that neither directory
is part of any alternate custom sandbox bind mount if one is configured.

The exact owner-only credential installation command in that terminal is:

```sh
eka_relay install
```

Enter the workspace `EKA-Dev` key for service account
`eka-dev-inference`, key name `eka-dev-haiku`, at the masked prompt. The
item is stored with service name `com.eka.EKA-Dev.eka-dev-haiku`. The relay
writes it through macOS Security.framework in the owner relay process.
The credential stays out of arguments, environment variables and logs. Installation
checks item presence without retrieving the value. Inspect the item's
Access Control in Keychain Access if needed. Keep access subject to the
owner prompt and the trusted-application list empty. Delete the item
through Keychain Access for rollback, and retain the spend ledger across
relay shutdown or key replacement.

Initialize the Anthropic ledger once and check that it shows zero usage
and disabled dispatch. An existing ledger must be preserved.

```sh
eka_relay initialize
eka_relay status
```

## Prepared connectivity request

Only an exact, fixed synthetic JSON request is accepted by the prepared
relay. The request asks for the color of a fictional blue cube using a
closed object schema. It contains no EKA question, evidence or customer
data. The provider, model, HTTP method, endpoint, API version and exact
body are fixed. It uses `POST https://api.anthropic.com/v1/messages`,
`claude-haiku-5-5`, `anthropic-version: 2026-10-21`,
`output_config.format.type: json_schema` and at most 64 generated tokens.
Sampling, tools, streaming, cache directives, redirects and retries
are absent.

A private SQLite transaction holds the full $0.01 before any credential
read or send. A unique slot prevents another attempt after a restart. The
ledger counts settled usage plus outstanding holds against $5. The
prepared ceiling rates are $5 and $25 per million input and output tokens,
respectively. A 1,024 input-token bound and 64 output-token bound give
$0.00672 at those rates. Timeouts, unknown responses and invalid usage
retain the hold. A recognized usage overrun records the amount and halts
further attempts. The ledger and status expose only counts, timing of the
reservation, and its outcome. A deleted or manually replaced ledger
cannot establish historical headroom. Preserve it as an operational control.

## Pre-dispatch gate

The Mac Keychain ACL, real provider metadata, API version acceptance,
token bound and applicable pricing remain unverified. Linux tests use a
synthetic credential canary and an injected local exchange. They exercise
the exact protocol, policy, strict structured parsing and spend states.
They cannot establish native Mac Keychain behavior or entitlement to the
pinned API/model. Before authorizing even the one request, verify these
on the owner side, including pricing and any premiums against the
thresholds above. An independently reviewed change is needed to enable
the disabled smoke command. Any future connection from the RAG
application requires an authorized host transport, an egress policy for
the actual data and a tested non-bypassable relay admission boundary.
