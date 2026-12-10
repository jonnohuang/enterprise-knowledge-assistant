# EKA 2.3 hosted campaign proposal

EKA 2.2 closed at `130451f98254f335d601039c1eb40e51f91e10be` under
`EAEP-2026-12-09-EKA22-ACCEPTED`. The A3 allowance is retired.
EKA 2.3 prepares this synthetic-only campaign for independent review and
EAEP approval. Live activation is unset in source. Preparation made no
Gemini requests and incurred no provider spending.

## Offline verification

Run from the repository root on the pinned toolchain.

~~~sh
uv run --offline --locked python -m src.eka.evaluate_hosted check
uv run --offline --locked python -m src.eka.evaluate_hosted run --split development --output /tmp/eka23-dev.jsonl
uv run --offline --locked python -m src.eka.evaluate_hosted run --split holdout --output /tmp/eka23-holdout.jsonl
uv run --offline --locked python -m src.eka.evaluate_hosted score /tmp/eka23-holdout.jsonl
uv run --offline --locked node scripts/hosted-browser.mjs
~~~

The browser command expects Node with native WebSocket support and Chrome
on the path as `google-chrome`. Set `EKA_CHROME` to another Chrome executable
if needed. It builds a disposable local index, loads the normal browser
page, tests rejection of an unapproved question, submits the approved
question, follows a citation and checks the exact excerpt and keyboard focus.
Set `EKA_BROWSER_REPORT` to an unused path to retain a synthetic DOM summary.

The benchmark runner writes a new JSONL file with run metadata, cold index
build or warm reuse, per-case stage outcome, citations and evidence,
failure category and redacted provider accounting. A failure can leave
a partial report. Keep partial and failed runs. Mock scores are diagnostic
and record no hosted or independently reviewed semantic quality.

The 80 document fragments are split across ten equipment families and two
synthetic tenants. There are 40 development and 40 holdout cases, each with
20 answerable and 20 unanswerable questions. Retrieval and end-to-end
score the same current ranked top five. Evaluation reuses that one
authorized ranking per case and revalidates it before generation. Curated
generation uses its own explicitly named current evidence and never relies
on ranking. Adversarial and lifecycle checks use the deterministic pytest
suite, including query and document egress, auth, stale evidence, mock wire
validation, deadlines, persistent reservations and concurrency.

See the [frozen rubric](../evaluation/hosted-r1/rubric.md) for judging and
independent review. To apply an adjudicated or individual review, use
`score REPORT --review REVIEW.json`. Tie the review to the exact report
with `report_sha256`. Include a `provenance` record describing the reviewers,
independence, adjudication and any moderation findings. In `judgments` supply
one entry for each emitted answer with `stage`, `case`, a `claims` array with
one supported/contradicted/insufficient label per claim in order, and
boolean `correct`. Reports keep invoked and measured denominators visible.
Claim support and answer correctness with emitted claims remain unmeasured
until scoring receives complete review labels. Reports with a partial
campaign or empty denominators do not establish a pass.

## Proposed consolidated allowance

Approve the exact [campaign manifest](../evaluation/hosted-r1/campaign.json)
and a clean execution SHA. The manifest records corpus and label hashes,
model and instruction versions, principal scope, fixed demonstration
question, credential route, limits and stop conditions. Allow only these
synthetic payloads to the Gemini Developer API in `eka-dev` through the
retained sandbox-scoped `GEMINI_API_KEY` custom-secret route and pinned
HTTPS endpoint. Model requests use `gemini-embedding-001` at 768 dimensions
with separate document and query tasks and `gemini-3.1-flash-lite` with the
accepted response version, structured response schema, temperature zero
and minimal thinking. The runtime requires exact-excerpt grounding.

| Segment | Document embeddings | Query embeddings | Generation | Count tokens | Attempts | Reserved inference tokens | Paid-tier equivalent |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Build once | 80 | 0 | 0 | 80 | 160 | 20,480 | $0.0030720 |
| Development baseline | 0 | 40 | 80 | 120 | 240 | 215,040 | $0.1039360 |
| Development corrective, if needed and approved | 0 | 40 | 80 | 120 | 240 | 215,040 | $0.1039360 |
| Holdout once | 0 | 40 | 80 | 120 | 240 | 215,040 | $0.1039360 |
| Browser demonstration | 0 | 1 | 1 | 2 | 4 | 2,816 | $0.0013184 |
| **Maximum** | **80** | **121** | **241** | **442** | **884** | **668,416** | **$0.3161984** |

The calculation uses one exact token-count request per dispatch, at most
256 input tokens per embedding and 2,048 input plus 512 output tokens per
generation including thinking. Count calls are included as provider
attempts and excluded from the reserved inference-token and price totals.
The reviewed rates carried forward from EKA 2.2 are 150 nano-USD per
embedding input token and 250/1,500 per generation input/output token.
These amounts estimate reservation exposure under the prior rates. The
provider's actual model quotas, count endpoint availability and billing
rules for the proposed run still need owner confirmation. Proposed actual
spending is zero on a confirmed dedicated Free-tier project.

The compatible completed campaign index is reused for every phase and
restart. EKA 2.2 smoke metadata and identity evidence are reused without
repeating its metadata/preflight experiment. Its one-document index and
exact counts are for different payloads and are inapplicable to this
campaign. No second full index is included.

One provider request can be in flight. Attempts start at least four
seconds apart and include count requests. At the proposed cadence the
timing floor is approximately 59 minutes for the full allowance. Real
project quotas can require a lower cadence or a revised campaign.
Provider count and embedding deadlines are five seconds each and
generation has up to 30 seconds. The hosted query deadline is 52 seconds,
including two counts, embedding, generation, pacing and local checks.
An evaluator stage has a 120-second outer provider deadline and the
single build has 1,200 seconds. HTTP request size is 16 KiB. Wire bodies
are capped at 4 KiB outbound and 64 KiB inbound. There are zero automatic
retries and zero alternate providers.

## Approval and execution sequence

1. Cloud Chat reviews the engineering diff, frozen manifest and rubric
   without using holdout outcomes to tune. EAEP reviews the dedicated Free
   tier, retention/training terms, endpoint, payloads, rate envelope,
   cost ceilings, incident owner and proposed execution window. Verify
   available quotas and accounting before the first dispatch. A paid
   plan or unverified account cannot satisfy the zero-spend proposal.
2. An approved activation change records the new EAEP reference, exact
   manifest hash and one absolute path to a pre-initialized owner-only
   campaign ledger in persistent sandbox storage. Initialize that ledger
   once with the reviewed manifest using `UsageLedger`. Record the clean
   execution SHA and never recreate or roll back the ledger mid-campaign.
   Reuse the approved persistent credential binding. No key values are
   captured in reports or supplied via the browser. The standard offline
   image remains the credential-free container gate. A live environment
   needs the reviewed curl version and the read-only frozen fixture tree.
3. Using one persistent corpus database, run the development baseline
   with `python -m src.eka.evaluate_hosted run --mode live --split development
   --database PATH --output NEW_REPORT` after activation. The runner indexes
   once, and the operator can equivalently use `python -m src.eka.demo
   build-hosted PATH` first. The default server uses offline adapters.
   To exercise the one approved demo question, start the normal launcher
   with `EKA_PROVIDER=gemini`, `EKA_DATABASE` pinned to this database and
   the authorized synthetic principal. Supply the local demo token through
   the existing runtime settings.
4. Diagnose ordinary failures on development. A corrective round is one
   optional pass using `--round corrective` on development before holdout.
   Record the hypothesis, configuration, exact reviewed SHA and approval
   coverage prior to dispatch. The allowance does not include an embedding
   model change or a reindex. Once holdout starts, development cannot run
   again on the same ledger. Open holdout once with `--split holdout`.
   Use a fresh family-separated holdout if any result informs a change.
5. Stop on unexpected charges, security or scope violations, drift in
   model/token accounting, timeout/unavailable provider, 429 or exhausted
   limits. Monitor the provider/account console during the campaign and
   reconcile after each phase. Run `python -m src.eka.evaluate_hosted stop
   LEDGER_PATH` to persist a halt, then shut down the operator run. A halt
   can prevent later dispatch, while a provider may finish a request it
   already accepted. Never retry or reset a consumed slot after a crash.
   Record ordinary relevance, completeness, grounding and abstention
   failures with their denominators. They leave the remaining cases runnable.
   Reconcile provider attempts and token usage against the ledger without
   creating additional provider requests.

Before any EKA hosted quality claim, apply recall@5 ≥85%, claim support
≥95%, correctness ≥80%, abstention recall ≥90%, citation integrity 100%
and zero security violations. Source-visible holdout and individual-author
labels limit independence. An independently curated blinded holdout and
the existing two-reviewer plus adjudicator procedure remain necessary for
an independently human-reviewed semantic acceptance claim.
