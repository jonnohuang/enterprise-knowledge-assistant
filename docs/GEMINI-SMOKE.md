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

## Dedicated project and first dispatch

1. After separate EAEP provisioning authorization, create a dedicated Google
   Cloud project for this synthetic experiment. Import or select it in Google
   AI Studio. Create a currently supported project-specific Gemini API key
   restricted to the Generative Language API. Add source restrictions if
   supported by the approved route. Keep the key in the approved secret store
   and make it available only to the single operator. Verify approved product,
   region, data handling and retention, model availability, project quota and
   model pricing. Billing requires its own authorization. Use the reviewed
   TLS egress route to `generativelanguage.googleapis.com`.
   [Gemini API key setup](https://ai.google.dev/gemini-api/docs/api-key) ·
   [Model availability](https://ai.google.dev/gemini-api/docs/models) ·
   [Pricing](https://ai.google.dev/gemini-api/docs/pricing)
2. Obtain EAEP authorization to dispatch for the reviewed commit and fixture
   digest. Establish trustworthy conservative input-token ceilings for each
   embedding and for the complete generation request, including instructions,
   schema, evidence ID and provider framing. Approve the expected model version,
   upper-bound rates for the applicable tier rounded up to nano-USD per token,
   and the per-run spend ceiling in nano-USD. Record the measurement basis and
   pricing with the approval. The runner reserves both embedding ceilings plus
   the generation input ceiling and 512 output tokens. Reserve spend at those
   upper bounds before dispatch and retain reservations after failure. A project
   billing alert is separate from the runner's reservation cap. Leave dispatch
   pending if trustworthy input bounds, pricing, or model compatibility cannot
   be established.
3. From a terminal on the approved private host, use the reviewed commit and
   run once with a single operator and an immutable corpus and permissions.
   Set these shell variables from the approval record. Enter the key at the
   hidden terminal prompt.

   ```sh
   uv run --locked python -m src.eka.evaluate_smoke live \
     --approval "$EAEP_APPROVAL" \
     --expected-generation-version "$GEMINI_GENERATION_VERSION" \
     --embedding-input "$EMBED_INPUT_CEILING" \
     --generation-input "$GEN_INPUT_CEILING" \
     --embedding-rate "$EMBED_RATE_NANO_USD" \
     --generation-input-rate "$GEN_INPUT_RATE_NANO_USD" \
     --generation-output-rate "$GEN_OUTPUT_RATE_NANO_USD" \
     --spend-cap "$RUN_CAP_NANO_USD"
   ```

4. Save the exit status, fixture digest and redacted usage report with the EAEP
   record. Generation usage separates reported prompt and output tokens, with
   thinking tokens included in output. The single-embedding response has no
   required token counts in this contract. Its report records the reserved
   ceiling and requires reconciliation against provider-side usage and billing.
   Stop after the first result and revoke the smoke key under the approved
   procedure. Review a quota error, timeout, usage or model mismatch, or
   grounding failure before considering any rerun. Any provider-side effects
   are outside the reach of local cancellation.

Mocked HTTP tests establish the client's wire expectations. Live availability,
the actual version reported by Google, usage and billing reconciliation, and
observed latency remain first-dispatch checks.
