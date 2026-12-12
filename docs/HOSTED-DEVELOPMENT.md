# EKA hosted development

## Public hosted demo

The hosted demo is an experimental Gemini sample. The WixQA and IBM workflows run in
the offline portfolio app and its recorded replay. Public hosted egress uses
the existing approved synthetic sample. [Portfolio candidate](PORTFOLIO-V1.md)

Use macOS or Linux with the [pinned uv version](../QUALITY-GATES.md) and
curl 8.4 or later. Copy [`.env.example`](../.env.example) to `.env` and
set `GEMINI_API_KEY` to your own Gemini Developer API key. You can also export
the key in your environment. Exported values take precedence over the local
`.env`, which is Git-ignored.

```sh
./scripts/start-demo.sh --hosted
./scripts/stop-demo.sh
```

The first launch embeds one included training-timer document. The browser
offers a supported question and a missing-fact example. The demo sends only
the included synthetic sample plus its predefined questions to Gemini.
Requests use your project's quota and billing settings.

| Setting | Supported values |
| --- | --- |
| `EKA_EMBEDDING_MODEL` | `gemini-embedding-001` (default), `gemini-embedding-2` |
| `EKA_EMBEDDING_DIMENSIONS` | `768` (default), `1536`, `3072` |
| `EKA_GENERATION_MODEL` | `gemini-3.1-flash-lite` (default), `gemini-3.5-flash-lite` |
| `EKA_DAILY_ATTEMPTS` | Daily request cap for the local demo, default `60` |

Restart after changing settings. The launcher keeps one index per embedding
model and dimension in the checkout's ignored `var/quick-start/` directory.
Generation model changes reuse the compatible index.

## Private customer Gemini R2

The free-form customer runtime passes guided and typed questions through the
same provider adapters and uses returned vectors to rank authorized reviewed
passages. Recording transports verify this path, including the browser
workflow. Paid execution requires separate approval and the existing durable
ledger. [R2 scope, activation and focused acceptance](CUSTOMER-LIVE-R2.md)

## Private customer Gemini R1

The customer scenarios have a separate private inference path. It uses
Gemini 3.1 Flash-Lite with Gemini Embedding 1 at 768 dimensions and standard
dense ranking. The model selects authorized evidence IDs. EKA emits the
exact passages and rechecks access and citation integrity. Only six reviewed
questions may reach the provider, including differently worded two-source
questions and unsupported questions for each category. The same fictional
tenant is used throughout. The escalation fixture stays local.

The owner grant is `EAEP-2026-12-11-EKA4-PUBLIC-DATA-R1`. Its active window
ends December 12, 2026 at 2 p.m. Pacific and has a cumulative $5 limit,
including any credit consumption. Activation uses the reviewed packet digest,
the exact grant, the existing dedicated credential route and the existing
shared ledger. The app verifies the destination and encoded payload before
reservation, holds full potential billed output, and stops when rights,
authorization, project or provider terms, spend or expiry cannot be
verified. The endpoint binds to loopback.

Review the exact [question and document packet](../src/eka/portfolio_data/hosted-packet.json)
and [provenance](../src/eka/portfolio_data/provenance.json). To compute the
packet hash without using the provider:

```sh
uv run --locked python -m src.eka.demo review-portfolio-hosted
```

After the existing grant prerequisites are verified and the reviewed
activation binds this packet hash, use the owner's existing sandbox Gemini
credential and shared state. Below uses a new local **index**, with the
existing immutable ledger path for all spending.

```sh
export EKA_PROVIDER=gemini-portfolio EKA_MODE=demo
export EKA_DEMO_PRINCIPAL=aster-operator EKA_BROWSER_SESSIONS=1
export EKA_DEVELOPMENT_STATE="$HOME/.local/share/eka/eka23-development"
export EKA_DATABASE="$EKA_DEVELOPMENT_STATE/portfolio-customer-v1.db"
EKA_DEMO_TOKEN=$(uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(32))')
export EKA_DEMO_TOKEN
uv run --locked python -m src.eka.demo build-portfolio-hosted "$EKA_DATABASE"
uv run --locked python -m src.eka.demo serve --port 8076
```

For the existing Mac sandbox browser route and observed results, follow the
[live owner review](CUSTOMER-LIVE-ACCEPTANCE.md#owner-browser-review).

Open [the private loopback demo](http://127.0.0.1:8076/) only after the index
build succeeds. Test **Keep DNS with my registrar**, **Ask for a guarantee**,
**Diagnose a failed Atlas index and search** and **Investigate a missing
DataPower metric**, in that order. Verify both citations per supported
answer and an abstention per unsupported question. Stop if the next
reservation cannot be covered or if the provider returns an unresolved
failure. Stop the server with Ctrl-C and read the same ledger afterward.
Do not reuse the profile beyond the grant expiration.

Credential-free integration tests cover the protocol and authorization.
The [bounded live report](CUSTOMER-LIVE-ACCEPTANCE.md) records both correct
multi-source answers, the correct IBM abstention and the Wix false answer.

## Owner sandbox runtime and evaluation

The FastAPI demo uses the existing Free-tier Gemini project and completed
`gemini-embedding-001` index. EAEP standing authorization
`EAEP-2026-12-10-EKA-DEV-STANDING-R1` covers synthetic development. Keep
billing disabled and use the existing sandbox-provided `GEMINI_API_KEY`.
Use a single shared development state directory and start with one server
worker. The service listens on loopback.

For Mac access, use `./scripts/start-demo.sh --sandbox` and
`./scripts/stop-demo.sh --sandbox`. See the [Quick Start](../README.md#quick-start).
It publishes Mac IPv4 localhost and binds the backend on the sandbox's
IPv4 interfaces. In this mode, EKA accepts the sandbox's exact IPv4 gateway
peer in addition to loopback. Requests still need a single localhost Host
header, and query and evidence routes require the same demo bearer token.
Uvicorn ignores forwarded headers. Startup checks health, readiness and
the UI over the forwarded Mac connection before opening the browser.
Sandbox process details and the redacted server log are under
`~/.local/share/eka/quick-start` inside `eka-dev`.

```sh
export EKA_DATABASE="$HOME/.local/share/eka/eka23-campaign-r1/index.db"
export EKA_DEVELOPMENT_STATE="$HOME/.local/share/eka/eka23-development"
export EKA_PROVIDER=gemini-development
export EKA_GENERATION_MODEL=gemini-3.1-flash-lite
export EKA_MODE=demo EKA_DEMO_PRINCIPAL=aster-operator EKA_BROWSER_SESSIONS=1
EKA_DEMO_TOKEN=$(uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(32))')
export EKA_DEMO_TOKEN
uv run --locked python -m src.eka.demo serve
```

Open [the local demo](http://127.0.0.1:8000). Select firmware `2.1`, ask “A badge came out wrong. What container
does it go in and what paperwork goes on it?”, and open the citation links.
Ask “Can I copy the front and back onto one badge in the same job?” with
the same firmware to see an abstention. The browser accepts exact
predefined synthetic development queries for the current principal and
firmware. Arbitrary text is rejected before provider dispatch. Evidence
links recheck access when opened. Other tenants' source routes return 404.

One embedding and one structured generation request normally handle a
query. Gemini selects evidence IDs, and EKA constructs the excerpts from
the authorized current index. The app rejects unknown IDs and discards
selected IDs when the model explicitly abstains. Citation integrity is
checked deterministically. Semantic relevance and completeness are
measured separately. Query limits
apply before dispatch, without remote token counting. Usage is reserved
in SQLite before each hosted request, including retries and metadata calls.
Rows store model, method, status, normalized outcome, timing, and reported
usage when available. The shared state allows one in-flight provider
operation. Per-model rolling request and input-token windows pace the
standing development workload, with up to two transient retries and
exponential backoff and jitter inside the request deadline. Repeated
transient failures open a 60-second circuit.
Authentication and quota failures pause calls to the affected model for
five minutes and return distinct outcomes.

Use the same existing private state directory and ledger for every browser
and evaluation run. The owner's per-model limits, external usage entries,
and conservative token reservations are documented in the
[development model quota revision](DEVELOPMENT-MODEL-QUOTAS.md).
`EKA_DAILY_ATTEMPTS` applies to the separate BYOK demo only. Stop for
persistent provider quota or authentication errors, security incidents,
or any indication of charges. Gemini is the only external inference
endpoint.

## Evaluation

Use the same shell configuration and run the evaluation commands from
the repository root. `probe` checks model availability in the current
project. A successful probe does not guarantee inference compatibility
or establish model quota.

```sh
uv run --locked python -m src.eka.evaluate_development probe
uv run --locked python -m src.eka.evaluate_development pilot
uv run --locked python -m src.eka.evaluate_development development
uv run --locked python -m src.eka.evaluate_development freeze
uv run --locked python -m src.eka.evaluate_development holdout
```

Compare pilots across candidate models with `EKA_GENERATION_MODEL`. Review
development results before freezing. The holdout validates the frozen
configuration, including the reported Gemini version. Each report keeps
case attempts, retains failures, and skips completed cases on resume.
The reports and usage database are separate from the historical campaign
and recovery records. If an experiment changes the application
configuration, preserve its prior report under a different filename and
keep the existing usage database.

To run the browser verification with Chrome and Node 24, use
`uv run --locked node scripts/hosted-browser.mjs` with
`EKA_PROVIDER=gemini-development`. Supply unused output paths in
`EKA_BROWSER_REPORT` and `EKA_BROWSER_SCREENSHOT` to collect evidence.
The script generates a disposable demo token and launches the normal
loopback app. The same command with the provider unset runs offline using
mocked Gemini.

## Model selection

The six-case synthetic pilot covered a firmware-specific procedure, an
answer requiring two sources, a symptom, a missing fact, conflicting
sources, and an unknown firmware version.

| Model | Functional pilot | End-to-end median | Finding |
| --- | --- | --- | --- |
| Gemini 3.5 Flash-Lite | 5/6 completed | 13.0 s | All three answerable cases cited every required source group. The conflicting-source case returned an invalid structured draft. |
| Gemini 3.8 Flash | 0/1 completed | — | The project listed the model and the first structured inference returned HTTP 400. The pilot stopped there. |
| Gemini 3.1 Flash-Lite | 6/6 completed | 14.2 s | All three answerable cases cited every required source group. All three unanswerable cases abstained. Four transient HTTP 503s recovered within the retry budget. |

Gemini 3.1 Flash-Lite was selected for development and the browser demo.
The [live browser record](../evaluation/hosted-development/evidence/browser.json)
shows the rendered two-part answer, citation navigation, missing-fact
abstention, unapproved-query denial and cross-tenant evidence denial.

## Development evaluation

The 40-case development run answered 19 of 20 answerable cases completely
and abstained on all 20 unanswerable cases. All 23 delivered citations
resolved to the exact excerpt. Recall at five was 97.5% and the answer
citations covered 23 of 25 required fact groups. Median end-to-end latency
was 14.4 seconds, including provider pacing, with a 31.5-second p95.
The one false abstention was a two-source handoff. One of its required
sources was missing from the top five. The report retains the timeout and
circuit-open outcomes from before resume.

## Frozen holdout

The holdout used the development freeze for the prompt, reported model
version, index, and retrieval depth. During provider
interruptions, the evaluation retained prior outcomes, waited through the
circuit cooldown, and finished untouched cases before revisiting interrupted
cases. The same request and scoring rules applied throughout.

| Metric | Development, 40 cases | Holdout, 40 cases |
| --- | ---: | ---: |
| Complete, relevant answers (single engineering review) | 19/20 | 18/20 |
| Abstention on unanswerable cases | 20/20 | 19/20 |
| Recall at five, mean per-case evidence-group recall | 97.5% | 97.5% |
| Required fact groups represented in citations | 23/25 | 24/25 |
| Exact citation integrity | 23/23 | 27/27 |
| Relevant and supported claims (single engineering review) | 23/23 | 24/27 |
| End-to-end p50 / p95, including pacing | 14.4 s / 31.5 s | 13.7 s / 28.9 s |

The held-out claim support score fell below the rubric's 95% gate in the
single engineering review. Two handoff answers included an unrelated
device's dispatch procedure, and an unanswerable question received
related guidance that omitted the requested fact. All cases completed
after resume. The recorded latency percentiles use each case's final
attempt. The usage report includes 261 hosted attempts across probes,
pilots, browser sessions, both splits, and retries. All traffic used the
existing Free-tier project with expected spend of $0. The prior
index, ledgers and benchmark matched their preserved checksums and Git
records. See the [evaluation evidence](../evaluation/hosted-development/evidence/summary.json).

## Next priorities

Improve retrieval for multipart questions by adding an authorization-aware
reranking or source-expansion step. Measure each required evidence group
before generation so a missing second source is visible. Use a new
development set for these changes.

Improve firmware clarification for requests with missing version information.
Measure provider latency separately from pacing and revisit per-attempt
deadlines against the observed tail while preserving the overall request
bound.
