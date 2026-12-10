# EKA 2.2 controlled Gemini smoke

The operator-only evaluator uses the Gemini Developer API v1beta. Candidate
models are `gemini-embedding-001` at 768 dimensions with separate retrieval
document and query tasks, and `gemini-3.1-flash-lite` with a JSON response
schema. The evaluator indexes a private temporary copy of one frozen synthetic
chunk, reopens the index read-only and runs one fixed question through
`QueryService`. A pass requires the expected complete excerpt and citation.
The provider receives the approved text, question, a null firmware field and
one opaque per-run evidence ID. The principal, tenant, visibility, chunk
identity and source paths stay local.

## Transport decision

The official Google Gen AI SDK offers typed models, service-specific client
operations and its own authentication and HTTP stack. The inspected source
declares additional dependencies including Google Auth and an HTTP client.
Adopting it would require pinning a release, reviewing a new dependency
resolution for CPython 3.14 and configuring authentication, retries and
deadlines explicitly. This smoke needs two small REST methods. The selected
transport uses curl 8.4 or newer and the Python standard library with the
existing uv lock. The SDK source is a cross-check for Gemini wire fields.
[Official SDK source at the reviewed revision](https://github.com/googleapis/python-genai/tree/4ad3c0e30c856e861cc499c77f94849506cedc40)

The runner sends one document embedding, one query embedding and one generation
in order. Preflight and embeddings have five-second deadlines. Generation has
a 30-second deadline. The inference calls have a 4 KiB serialized request cap
and a 64 KiB response cap. It disables curl configuration files and follows
zero redirects. It kills and reaps the child process on an interrupted or
timed-out wait. Google may still process a request it already received.
The key goes through a private input pipe and into the `x-goog-api-key`
header. Logs and the report omit keys, payloads and provider error bodies.
The embedding profile has a distinct live identity and the run starts with a
fresh index.

## Offline review

1. Review the published commit and the [fixture bytes](../evaluation/gemini-smoke)
   against [the checksum manifest](../evaluation/gemini-smoke/fixtures.sha256).
   The evaluator pins the manifest digest in code and ingests the verified
   bytes. Review the approved chunk identity and visibility in the case record.
2. Run the fixture verifier locally. A passing review includes the mocked smoke
   tests, frozen v1 and v2 checks, and both branch workflows.

   ```sh
   uv run --locked python -m src.eka.evaluate_smoke verify
   ```

## First smoke under EAEP amendment A1

Use the clean, authorized commit on the approved private operator host.
Confirm the restricted project is still free-tier and keep billing disabled.
The `--confirm-free-tier` flag records the operator's confirmation. Metadata
and token-count responses do not report the project's billing tier. Enter the
key once at the hidden terminal prompt.

```sh
uv run --locked --offline python -m src.eka.evaluate_smoke live \
  --approval EAEP-2026-12-09-EKA22-GEMINI-SMOKE-01-A1 \
  --confirm-free-tier --discover-generation-version
```

### Docker Sandbox credential

Custom-secret registration binds the replacement to a host and header at the
proxy. For an existing session whose `GEMINI_API_KEY` is absent, reattach to
the sandbox with the generated placeholder in the session environment. From
a private Bash session on the host, paste the registration's placeholder at
the hidden read prompt. Use the sandbox name of the registered binding.

```bash
( read -rs -p 'Registered sandbox placeholder: ' GEMINI_API_KEY &&
  export GEMINI_API_KEY &&
  sbx run --name eka-dev -e GEMINI_API_KEY )
```

In the attached session, use the authorized smoke command with
`--sandbox-credential`. This mode accepts only the Docker placeholder from
`GEMINI_API_KEY` and requires the configured Docker HTTPS proxy to reach the
fixed Gemini API endpoint. The placeholder goes in the scoped
`x-goog-api-key` header through curl's stdin. It stays out of repository
files and command arguments. [Docker custom secrets](https://docs.docker.com/ai/sandboxes/configuration/credentials/#custom-secrets) · [Session environment](https://docs.docker.com/ai/sandboxes/usage/#set-environment-variables)

### Execution and reconciliation

The runner checks the fixture and curl locally. It resolves the private
temporary workspace before publishing the corpus. A
`local_preparation_failed` result gives the failing step in
`preflight.local_check` without logging exception text or paths.

The original A1 commit `6ff07fc` needs a physical temp path on macOS. From
that commit, set the physical path for this process by prefixing the command
above with `TMPDIR="$eka_tmp"` after
`eka_tmp=$(cd -P "${TMPDIR:-/tmp}" && pwd -P)` succeeds.

The runner then makes two model metadata
GETs and three synthetic `countTokens` POSTs, counting the exact generation
request with the evidence ID that will be used for inference. These five
requests perform no inference. Unsupported counting, invalid metadata, an
over-limit count or any network failure stops the run before embedding.
The authorized calls then run in order, up to eight provider attempts in
total, with five seconds for each metadata, token-counting and embedding
request and 30 seconds for generation. The runner uses zero retries and zero
fallback. The redacted report records elapsed milliseconds for each attempted
request, including the request that timed out.
The limits remain 1,024 input tokens per embedding, 4,096 generation input
tokens and 512 output tokens. The maximum reservation is 2,099,200 nano-USD
against a 2,100,000 cap. Actual spending must remain zero.

A1 discovery records the `modelVersion` from the single Flash-Lite generation
response. It accepts the specified base model or a numeric revision of that
model and preserves all other response and grounding checks. Metadata
`version` is a separate field. Outside A1 discovery, provide the approved
exact version using `--expected-generation-version`.
[Model metadata schema](https://github.com/googleapis/googleapis/blob/master/google/ai/generativelanguage/v1beta/model.proto) ·
[CountTokens and generation response schema](https://github.com/googleapis/googleapis/blob/master/google/ai/generativelanguage/v1beta/generative_service.proto)

Save the redacted JSON result. Reconcile its attempts, preflight counts,
reported generation usage, and embedding reservations against the dedicated
project's usage and billing record for the run window. Record observed usage
and zero actual spend, or any unavailable provider counters, with the smoke
result. Retain the development key in the approved secret store. Stop after
the first result.


### Next sandbox smoke

Wait for renewed authorization covering the timing revision and a new
single run in `eka-dev`. On the authorized commit, start a fresh sandbox
login shell and use the existing persistent placeholder.

```sh
uv run --locked --offline python -m src.eka.evaluate_smoke live \
  --approval EAEP-2026-12-09-EKA22-GEMINI-SMOKE-01-A1 \
  --confirm-free-tier --discover-generation-version --sandbox-credential
```

The CLI uses the A1 identifier to select the existing discovery mode. Record
the renewed execution authorization separately. Retain the redacted timing,
grounding result and any reported model version and usage. Reconcile project
usage and charges for the run window before considering any further run.
