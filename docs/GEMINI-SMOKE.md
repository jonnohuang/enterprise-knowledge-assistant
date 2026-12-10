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
in order. Each attempt has a five-second deadline, a 4 KiB serialized request
cap and a 64 KiB response cap. It disables curl configuration files and follows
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

## Operator preflight

Use the clean replacement commit from the single approved private operator
host. Confirm the dedicated project is still on the free tier, the key remains
restricted to the Generative Language API, and the approved spend ceiling is
zero. Use only the approved TLS route to `generativelanguage.googleapis.com`.

Obtain EAEP approval for the two authenticated metadata GETs and the three
synthetic `countTokens` POSTs below before running this block. Metadata sends no
fixture text. Counting sends only the frozen inputs and a placeholder evidence
ID. The block performs no embedding or generation. Set `EAEP_APPROVED_SHA` to
the reviewed preflight commit. The hidden prompt validates key format locally
before the first network call. It keeps the key out of shell history,
environment variables, process arguments and output.

```sh
test "$(git rev-parse HEAD)" = "${EAEP_APPROVED_SHA:?}" &&
test -z "$(git status --porcelain)" &&
uv run --locked --offline python - <<'PY'
import json
import warnings
from getpass import GetPassWarning, getpass
from time import monotonic

from src.eka.evaluate_smoke import FIXTURE_DIGEST, load_fixtures
from src.eka.gemini_http import (
    LIVE_EMBEDDING_PROFILE, GeminiHTTP, SmokeLimits, _ENDPOINT, _request,
    _request_payload, check_curl,
)
from src.eka.generation import GenerationInput, SourceExcerpt
from src.eka.hosted import (
    GENERATION_INSTRUCTION, GENERATION_MODEL, MAX_OUTPUT_TOKENS, GenerationRequest,
)

try:
    case = json.loads(load_fixtures()["case.json"])
    check_curl()
    limits = SmokeLimits(1024, 4096, 150, 250, 1500, 2100000)
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        key = getpass("Gemini preflight API key: ")
    GeminiHTTP(key, GENERATION_MODEL, limits)  # Local format check only.
except (ValueError, EOFError, GetPassWarning, KeyboardInterrupt):
    raise SystemExit("Local preflight failed (fixture, curl or key input).") from None

def read_model(model, method="", body=None):
    try:
        status, raw = _request(
            f"{_ENDPOINT}/models/{model}{method}", key,
            None if body is None else json.dumps(body), monotonic() + 5,
        )
        if status == 200:
            result = json.loads(raw)
            if isinstance(result, dict):
                return result
    except (Exception, KeyboardInterrupt):
        pass
    raise SystemExit(f"Preflight failed for {model}{method or ' metadata'}. Stop for review.")

embedding = LIVE_EMBEDDING_PROFILE.name
for model, method, minimum_input, minimum_output in (
    (embedding, "embedContent", limits.embedding_input, 0),
    (GENERATION_MODEL, "generateContent", limits.generation_input, MAX_OUTPUT_TOKENS),
):
    info = read_model(model)
    if (
        info.get("name") != f"models/{model}"
        or method not in (info.get("supportedGenerationMethods") or ())
        or (info.get("inputTokenLimit") or 0) < minimum_input
        or (minimum_output and (info.get("outputTokenLimit") or 0) < minimum_output)
    ):
        raise SystemExit(f"Unexpected model metadata for {model}. Stop for review.")
    print(model, "metadata version:", json.dumps(info.get("version")))

for label, text in (("document", case["excerpt"]), ("query", case["question"])):
    result = read_model(embedding, ":countTokens", {"contents": [{"parts": [{"text": text}]}]})
    count = result.get("totalTokens")
    if type(count) is not int or not 0 < count <= limits.embedding_input:
        raise SystemExit(f"Invalid or over-limit {label} token count. Stop for review.")
    print(label, "tokens:", count)

request = GenerationRequest(
    GENERATION_MODEL,
    GENERATION_INSTRUCTION,
    GenerationInput(case["question"], None, (SourceExcerpt("0" * 64, case["excerpt"]),)),
    MAX_OUTPUT_TOKENS,
)
_, payload = _request_payload(request)
result = read_model(GENERATION_MODEL, ":countTokens", {
    "generateContentRequest": {"model": f"models/{GENERATION_MODEL}", **payload},
})
count = result.get("totalTokens")
if type(count) is not int or not 0 < count <= limits.generation_input:
    raise SystemExit("Invalid or over-limit generation token count. Stop for review.")
print("generation sample tokens:", count, "fixture SHA-256:", FIXTURE_DIGEST)
PY
```

Confirm 768-dimensional output support against Google's embedding documentation.
Record the exact expected generation response `modelVersion` from provider
evidence. The metadata `version` is a separate field. Confirm that the approved
input bounds cover provider framing and every possible 64-character evidence
ID, since the generation count uses one placeholder. If either model's count
endpoint is unsupported, including full-request counting for generation, use
a trustworthy EAEP-reviewed bound for the same model and complete input.
Keep inference pending if the bounds or exact expected version remain unverified.
[Metadata](https://ai.google.dev/api/models) · [Embedding](https://ai.google.dev/api/embeddings) · [CountTokens](https://ai.google.dev/api/tokens)

## First dispatch

After separate authorization to dispatch the replacement SHA, set
`EAEP_APPROVAL`, `EAEP_APPROVED_SHA` and `GEMINI_GENERATION_VERSION` from that
record. Run once. The runner rechecks curl and the frozen fixture before the
hidden key prompt.

```sh
test "$(git rev-parse HEAD)" = "${EAEP_APPROVED_SHA:?}" &&
test -z "$(git status --porcelain)" &&
uv run --locked --offline python -m src.eka.evaluate_smoke live \
  --approval "${EAEP_APPROVAL:?}" \
  --expected-generation-version "${GEMINI_GENERATION_VERSION:?}" \
  --embedding-input 1024 --generation-input 4096 \
  --embedding-rate 150 --generation-input-rate 250 \
  --generation-output-rate 1500 --spend-cap 2100000
```

The runner reserves 2,099,200 nano-USD against the 2,100,000 cap, with
512 generation output tokens. Save the redacted result and reconcile
embedding usage with provider records. Stop after the first result and
review any failure before considering a rerun. Retain the development key
in the approved secret store as authorized by the owner.
