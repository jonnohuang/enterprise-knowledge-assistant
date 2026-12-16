# EKA native Anthropic connectivity

The owner approved the Docker Sandboxes credential boundary for `eka-dev`.
The proxy substitutes the host-stored Anthropic secret on eligible HTTPS
requests inside that sandbox. The EKA transport sends only the documented
`proxy-managed` sentinel in the `x-api-key` header through the existing
Docker proxy. It reads no credential from the environment, passes no actual
key to curl and prints only redacted status. The previous Mac Keychain
preparation was superseded. The separate browser bridge on port 18804 has
no role in inference. [Docker credentials](https://docs.docker.com/ai/sandboxes/configuration/credentials/) · [Anthropic authentication and version migration](https://platform.claude.com/docs/en/api/migration-2026-10-21)

The owner verified the Anthropic secret is scoped to `eka-dev`, that no
Gemini secret is listed, and that network policy has an explicit Gemini
deny and a default-deny fallback. A credential-free Gemini reachability
probe returned the policy's explicit deny (HTTP 403). The native proxy
metadata check retrieved the exact model ID (HTTP 200) using the sentinel
and pinned `2026-10-21` version. No request to generate text was sent.
These checks leave existing network policy and secrets in place.

The host protects the credential value. Processes inside `eka-dev` can
use an eligible proxy binding independently of the EKA command, so
EKA's allowlist and ledger bound **requests made through EKA**. They
cannot enforce the $5 cap against a different process calling Anthropic
through the proxy. Keep the binding sandbox-scoped, reconcile aggregate
usage in the Anthropic workspace, and stop if other activity is present
or would consume the remaining headroom.

## Approved request shape and accounting

The one-shot command allows a single fixed synthetic body on
`POST https://api.anthropic.com/v1/messages` for `claude-haiku-5-5`,
using API version `2026-10-21`. It asks for the color of a fictional
blue cube and requests a closed JSON object via `output_config.format`.
The exact result must be `{"color":"blue"}`. The request uses standard
capacity, global inference, and no thinking blocks. Sampling parameters,
tools, streaming, caching directives, redirects and retries are absent.
The deadline is 30 seconds, and the output limit is 64 tokens.
[Haiku 5.5 model card](https://platform.claude.com/docs/en/models/haiku-5-5/overview) · [API versions](https://platform.claude.com/docs/en/api/versioning) · [Messages](https://platform.claude.com/docs/en/api/messages/create) · [Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) · [Thinking](https://platform.claude.com/docs/en/build-with-claude/thinking#configuring-thinking)

The public first-party rate for prompts up to 100,000 tokens is
$0.10 per million input tokens and $0.50 per million output tokens.
The higher tier is $0.50 and $2.50, respectively. Even at those higher
rates, the 1,024-input and 64-output engineering bounds cost $0.000672.
That calculation estimates a bound for the fixed payload and schema.
Provider-reported usage is checked after dispatch. EKA reserves the
full $0.01 before starting the request. The single durable slot survives
process restarts and remains consumed after an unknown outcome. A valid
response settles reported usage at the applicable published rate.
Unrecognized charges or unavailable usage retain the hold. A recognized
overrun records the charge and halts. EKA counts settled amounts and
outstanding holds against a separate $5 cumulative cap.
[Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing)

The ledger lives at `~/.local/share/eka/anthropic/usage.sqlite` in
`eka-dev`. It is separate from the historical Gemini ledger and any
earlier Mac preparation ledger. Preserve it across key rotation and
restarts. Reconcile workspace usage before replacing a lost ledger or
extending the request allowance.

## Operator checks before authorization

Run from the EKA checkout inside `eka-dev` with its existing locked
Python environment.

```sh
python -B -m scripts.anthropic_relay plan
python -B -m scripts.anthropic_relay verify-proxy
python -B -m scripts.anthropic_relay status
```

Run `python -B -m scripts.anthropic_relay initialize` once if the ledger
has never been created. The model-metadata check uses an authenticated
GET and sends no inference payload or corpus content. The `smoke` command
refuses paid dispatch unless the invoking operator explicitly supplies
the one-shot approval. Its CLI flag records that operational decision.
It cannot authenticate an owner or constrain unrelated sandbox processes.

After separate owner authorization, verify headroom and execute the one
attempt. Review the redacted result and ledger status before proceeding
toward P2-C. The Qwen fallback remains available and the Anthropic
generator has no browser or HTTP v1 route. Customer questions and
corpus text require applicable hosted-processing approval before they
can use the provider.
