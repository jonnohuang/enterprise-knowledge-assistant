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
a partial report. Keep partial and failed runs. Mock scores are diagnostic. The
[redacted aggregate evidence](../evaluation/hosted-r1/evidence/mock-6821c42.json)
preserves both original split scores, failure attributions, denominators,
fixture digests and raw report digests from clean implementation commit
`6821c42877a72d9c859c489b0b3150ad53637472`. Run the commands above on
that commit to reproduce it. Compare stage metrics and failure counts.
Elapsed time, generated evidence IDs and complete report digests vary
across replays. The corrected campaign retains those fixture digests and
the same mock behavior.

The 80 document fragments are split across ten equipment families and two
synthetic tenants. There are 40 development and 40 holdout cases, each with
20 answerable and 20 unanswerable questions. The holdout is frozen and
source-visible. Only development may inform tuning. Retrieval and end-to-end
score the same current ranked top five. Evaluation reuses that one
authorized ranking per case and revalidates it before generation. Curated
generation uses its own explicitly named current evidence and never relies
on ranking. Adversarial and lifecycle checks use the deterministic pytest
suite, including query and document egress, auth, stale evidence, mock wire
validation, deadlines, persistent reservations and concurrency.

See the [frozen rubric](../evaluation/hosted-r1/rubric.md) and the
[proposed individual-developer review protocol](#individual-developer-semantic-review)
for preparing and scoring a review sheet.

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

One provider request can be in flight. A minimum of six seconds between
attempts bounds the project to ten starts per rolling minute. All
442 count requests are included. The full schedule spans at least
88 minutes 18 seconds from first to last attempt, excluding pauses
between quota windows. Counts and embedding have five seconds each,
generation has 30 seconds, and the hosted HTTP query has 60 seconds
for four attempts, pacing and local checks. An evaluator stage has a
120-second outer provider deadline. The index build has 1,200 seconds.
HTTP request size is 16 KiB. Wire bodies are capped at 4 KiB outbound
and 64 KiB inbound. Zero automatic retries and zero alternate providers.

### Project quota windows

The owner must verify the dedicated project's current Free-tier RPM,
TPM, requests per day, quota reset time and time zone, countTokens
coverage, other traffic and billing status in its provider console.
Capture redacted quota values and the time of verification in the
approval record. Project-specific limits are currently unverified.
Budget counts as debits against their target model and any shared
project allowance until the provider's counting rules are confirmed.
Require headroom at the proposed cadence for up to ten requests per
rolling minute in either model bucket and in any shared bucket. At
worst, ten requests in a minute use a conservative 2,560 embedding
input tokens or 20,480 generation input tokens. If quota includes
output, provision up to 25,600 combined generation tokens per minute.
Reconcile the provider's minute windows and token accounting before use.

| Phase | Embedding-model requests | Generation-model requests | Shared project requests |
| --- | ---: | ---: | ---: |
| Index build | 160 | 0 | 160 |
| Each 40-case round | 80 | 160 | 240 |
| Browser demonstration | 2 | 2 | 4 |
| Full campaign | 402 | 482 | 884 |

Plan against the remaining daily quota after other traffic. A conservative plan gives the index build and each evaluation
round their own quota window. Run the browser demonstration in a
window with at least two remaining requests for each model and four
remaining in any shared bucket. Phases may share a window when the
sum fits every confirmed allowance. Finish a phase before pausing.
Resume the next eligible phase after the confirmed reset with the same
ledger and index. The quotas can reset at the provider; the campaign's
reservations, halt state and completed phases persist. The run has no
mid-phase pause or retry path. If an entire phase cannot fit a verified
window, leave activation closed and bring a revised schedule to EAEP.
If a quota error still occurs, halt and reconcile it before seeking any
further authorization.

## Approval and execution sequence

1. Cloud Chat reviews the engineering diff, frozen manifest and rubric
   without using holdout outcomes to tune. EAEP reviews the dedicated Free
   tier, retention/training terms, endpoint, payloads, rate envelope,
   cost ceilings, incident owner and proposed execution window. Verify
   available quotas and accounting before the first dispatch. A paid
   plan or unverified account cannot satisfy the zero-spend proposal.
2. Initialize the campaign ledger once under the runtime user's ownership
   in a trusted persistent directory with mode `0700`, using `UsageLedger`
   with the reviewed manifest. Keep the regular ledger file at `0600`.
   Record its generated `ledger_id` alongside the canonical absolute path,
   EAEP reference and exact manifest digest in the reviewed activation change.
   Activation checks directory and file ownership, permissions, path, ledger
   ID and manifest before accessing the credential route. It rejects symbolic
   links and a ledger file with multiple hard links. An open runtime also
   checks that the ledger still has the same device and inode. The operator
   must keep the directory and its ancestors under trusted control and
   prevent deletion, replacement, copying to a second execution site, or
   restoring an earlier database image. The local SQLite ledger cannot
   detect an owner restoring old contents with the same ledger identity
   across restarts. A missing, replaced or rolled-back ledger blocks any
   further campaign execution pending reconciliation and EAEP review.
   Reuse the approved persistent credential binding, the reviewed curl
   version and the read-only frozen fixture tree. Record the clean execution
   SHA. Reports and browser traffic use the existing runtime settings
   without provider key values.
3. Using one persistent corpus database, run the development baseline
   with `python -m src.eka.evaluate_hosted run --mode live --split development
   --database PATH --output NEW_REPORT` after activation. The runner indexes
   once, after validating the round's eligibility. If the build and first
   round need separate quota windows, use `python -m src.eka.demo
   build-hosted PATH` in the build window and start development after reset
   against the same database and ledger. The default server uses offline adapters.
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
   Keep r1 holdout questions, labels and outcomes out of tuning. New changes
   informed by exposed holdout findings require a separately frozen
   family-separated holdout for subsequent quality claims.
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

## Individual-developer semantic review

Propose this protocol to EAEP as a narrower owner-reviewed engineering
checkpoint. Freeze the corpus, labels, scoring rubric, code, model
configuration and report digest before assessment. Keep holdout locked
against tuning and use its single run for assessment only. Deterministic
citation, authorization and lifecycle checks apply separately to every
case and remain blocking.

1. **Owner review.** For every curated and end-to-end answer, the owner
   reads the question, applicable firmware, authorized source excerpts and
   frozen required facts. The owner marks each claim supported, contradicted
   or insufficient, records missing facts or conditions, and decides if the
   whole answer is correct. For abstentions and runtime failures, verify
   the recorded outcome and denominator. Record moderation findings and
   severity. Preserve the first-pass judgments and reasons.
2. **AI-assisted review.** Cloud Chat may check reproducibility,
   discrepancies, evidence references and completeness on an approved
   synthetic review package, after the owner's first pass is recorded.
   Log the AI assistance, its suggestions and any owner changes with
   reasons. The owner owns the final judgments. AI assistance supplies
   engineering review. Human judgment remains the source of semantic labels.
3. **Independent human review.** If the full acceptance claim is sought,
   use the canonical protocol with two technical support reviewers
   submitting separate first-pass sheets and a third adjudicator. Preserve
   initial agreement, disagreements and dispositions. An owner sheet,
   including AI-assisted owner review, supports only the narrower
   milestone if EAEP explicitly accepts it.

Use `score REPORT --review REVIEW.json`. Bind the review to the exact
`report_sha256`. Record the review type, reviewer identities or aliases,
first-pass and final sheets, AI assistance, disagreements, moderation and
adjudication in `provenance` or a referenced review record. Supply one
`judgments` entry per emitted answer with `stage`, `case`, the ordered
`claims` labels and boolean `correct`. Include claim rationale and
missing facts in the retained review sheet. Review both generation
stages separately. Partial reports and empty denominators cannot establish
a pass. Report gates with their counts and retain failed cases.

Apply recall@5 ≥85%, claim support ≥95%, correctness ≥80%, abstention
recall ≥90%, citation integrity 100% and zero security violations. Record
owner-reviewed measures as such. Independent human review and an
independently curated blinded holdout remain necessary for that stronger
acceptance claim.
