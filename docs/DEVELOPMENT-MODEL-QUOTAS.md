# EKA 3.4 development quotas and hosted comparison

The owner directed this revision for the dedicated, billing-disabled
Gemini development project. It supersedes the 280-attempt aggregate
ceiling and six-second pacing for standing development. Historical
`EAEP-2026-12-10-EKA-DEV-STANDING-R1` authorization, campaign and recovery
limits, reports and indices remain preserved. Record this owner decision
in the next consolidated EAEP governance update.

## Effective limits and provenance

| Model | Requests per Pacific day | Requests per minute | Input tokens per minute | Current source |
| --- | ---: | ---: | ---: | --- |
| Gemini 3.1 Flash-Lite | 500 | 15 | 250,000 | Owner supplied |
| Gemini Embedding 1 | 1,000 | 100 | 30,000 | Owner supplied |

The earlier dedicated-project AI Studio evidence listed the same limits.
Current project quota settings and billed-currency totals are unavailable
from the existing sandbox Gemini credential. Quota responses from the
provider take precedence over the local configuration. Development uses
the existing Free-tier project and credential with billing disabled.
[Historical project-console evidence](../evaluation/hosted-r1/evidence/eaep-recovery-r1/ledger-summary.json)

The standing runtime opens the existing owner-only
`development-usage.sqlite3` file. A new companion table stores input-token
reservations keyed by existing attempt IDs. The migration leaves the
original attempt table and recorded usage intact. Each attempt, including
retry and metadata requests, consumes one request in its model's daily
and rolling 60-second request windows. Request starts are spaced by
`60 / RPM` seconds per model. The limiter waits for request or token
capacity only within the current operation deadline.

Input reservations use serialized request bytes plus 256 tokens for
framing overhead. This is a conservative local estimate. The rolling
window uses the greater of the reservation and the provider-reported
input count when available. Recent older inference rows without either
number use the maximum request budget. Historical metadata contributes
zero input tokens. Reservation and attempt writes share one SQLite
transaction. The existing single in-flight lock, retry bound, circuit
breakers and dispatch egress checks still apply. A 429 stops the current
operation and triggers the persisted five-minute pause for that model.

On December 10 Pacific time, the original conservative 220-attempt
allowance for earlier all-keys traffic is charged to each configured
model's daily budget. The existing dashboard capture did not break out
those requests by model. The reserve applies on that Pacific date only.
Further unledgered usage sharing the project is entered separately by
model. The separate public BYOK sample retains its own
`EKA_DAILY_ATTEMPTS` setting and pacing.

### Shared configuration

The optional `development-quotas.json` belongs beside the shared ledger.
Use an owner-only regular file with mode `0600`. Every reservation reads
this shared configuration. Built-in limits apply when the file is absent.
Use lower owner-supplied overrides to reflect reduced headroom. Additional
supported models or higher limits require a current, applicable project
console record. `project_console` indicates operator-supplied console
evidence, with a redacted reference identifying that record. Independent
verification from the sandbox remains unavailable.

This example applies a lower Embedding 1 limit and records a separate
batch of observed project usage. Use the timestamp of the last request in
the batch with an explicit offset. Recent batches contribute to both
rolling windows, and all batches on the current Pacific day count toward
the daily bucket. Enter usage outside EKA's shared ledger and the historic
transition reserve to avoid double counting.

```json
{
  "models": {
    "gemini-embedding-001": {
      "rpd": 900,
      "rpm": 80,
      "input_tpm": 25000,
      "source": "owner_supplied"
    }
  },
  "external_usage": [
    {
      "model": "gemini-embedding-001",
      "at": "2026-12-10T15:30:00-08:00",
      "requests": 4,
      "input_tokens": 1900
    }
  ]
}
```

## Hosted retrieval

The restored execution record confirmed that both phases had already
completed. The original six-case pilot used 23 document embeddings and
six query embeddings. Device-aware RRF recovered the missing dispatch
source and reduced wrong-device excerpts from 8/30 to 1/30. That result
and the shared embedding headroom justified the remaining 12 queries.
The expansion reused the same isolated index. The 18-case cohort kept
documents, authorization, firmware and top five fixed across strategies.

| Hosted development method | Macro recall@5 | Groups at 5 | Complete multipart | Targeted wrong-device hits |
| --- | ---: | ---: | ---: | ---: |
| Dense | 12.5/13 | 16/17 | 3/4 | 28/85 |
| BM25 | 11/13 | 14/17 | 2/4 | 25/74 |
| RRF, depths 8, 20 and 50 | 12.5/13 | 16/17 | 3/4 | 23/85 |
| Device-aware RRF | 13/13 | 17/17 | 4/4 | 11/85 |
| Device-aware RRF + clause selection | 13/13 | 17/17 | 4/4 | 13/85 |

Device-aware RRF gained one top-five group and lost zero versus dense.
It moved the dispatch routing evidence into rank 3, and the warm-up
paraphrase fell from dense rank 1 to rank 4 while staying in the top five.
All seven methods completed 18/18 cases with zero scope violations and
zero security stops. The metrics are for the authored development set.
[Combined retrieval results](../evaluation/model-quotas-r1/hosted-combined.json) ·
[Pilot](../evaluation/model-quotas-r1/hosted-pilot.json) ·
[Remaining cases](../evaluation/model-quotas-r1/hosted-remaining.json)

All 41 embedding attempts succeeded, with zero retries or metadata calls.
The shared ledger estimated 19,065 input tokens for these calls. Gemini
returned an input count on 0/41 embedding responses. Provider-wire
p50/p95 was 257/299 ms across 41 attempts. Paired retrieval p50/p95 was
281/297 ms for the pilot and 282/349 ms for the expansion. These runs used
the rolling-window implementation before start spacing was added for the
grounding resume.

The 273 original shared ledger rows matched their pre-run digest after
retrieval, with successful SQLite integrity and foreign-key checks. The
accepted hosted index kept its previous checksum. The shared ledger had
620 requests of modeled Embedding 1 headroom after retrieval, including
the 220-request prior-traffic reserve.
[Read-only starting snapshot](../evaluation/model-quotas-r1/preflight.json)

## Grounding follow-up

The opt-in structured selector now abstains on explicit operating
conditions that have no reviewed applicability binding. The accepted
grounding fixtures are unchanged. The follow-up changed only the
access-hatch case in each of the three original evidence cohorts. It
reduced false answers from 2/11 to 1/10 with curated evidence and from
1/11 to 0/10 with either retriever. Complete-answer counts remained
9/10 curated and 10/11 retrieved. The hidden conflict and the “shuttle”
paraphrase remain limitations. Condition wording is a conservative
screen, with independent review required to judge entailment and
over-abstention. [Paired offline grounding follow-up](../evaluation/model-quotas-r1/grounding-conditions.json)

The hosted grounding comparison uses the same authorized curated rows for
both Gemini prompt variants and the structured local comparator.
It pins the synthetic fixture digest, uses the shared ledger and rechecks
current authorization and firmware before dispatch and release. The
temporary corpus index uses the local embedding adapter. It uses no Gemini
embeddings or actions. Completed prompt outcomes are checkpointed by case
and condition. Partial pairs stay outside paired denominators.

```sh
uv run --offline --locked python -m src.eka.evaluate_grounding \
  --gemini pilot --report /path/to/private-directory/pilot.json
```

The private directory must be mode `0700`. Use the same checkpoint for a
bounded resume. Use a new checkpoint with `--gemini remaining` only when
the pilot results and observed quota justify the expansion.

The initial grounding run completed five paired cases and retained one
successful prompt response from a sixth case. It stopped on the first
Flash-Lite HTTP 429 after 14 reservations, including 11 successful
responses and two transient timeouts. The 429 occurred with fewer than
15 locally recorded starts in the active minute, and local state showed
124 requests of remaining daily headroom. The cause of the provider
throttle remains unverified. The persisted quota circuit paused the
model for five minutes.
[Initial grounded-generation results](../evaluation/model-quotas-r1/hosted-grounding-pilot-initial.json)

After the cooldown, the paced resume finished the eight-case pilot with
five new successful calls and preserved all 11 saved prompt responses.
The revised prompt returned `ambiguous_firmware` where the existing
prompt gave a generic abstention. Both prompts missed the explicit
device alias. The observed differences and 119 requests of local
Flash-Lite headroom justified starting the remaining cases. The second
provider 429 stopped that phase after six complete pairs and one
successful unpaired response. It occurred with 14 locally recorded
starts and 29,854 reserved input tokens in the active minute. Six cases
were unattempted. The expansion remains paused at the saved checkpoint.
The private resume file is
`~/.local/share/eka/eka23-development/grounding-r1-comparison/remaining-checkpoint.json`.
[Completed pilot](../evaluation/model-quotas-r1/hosted-grounding-pilot.json) ·
[Partial expansion](../evaluation/model-quotas-r1/hosted-grounding-remaining.json)

| Path, 14 paired curated cases | Complete answers | False answers / answered | False abstentions / answerable | Correct reason / expected abstentions |
| --- | ---: | ---: | ---: | ---: |
| Existing prompt, Gemini | 5/7 | 3/8 | 1/7 | 4/7 |
| Revised prompt, Gemini | 5/7 | 3/8 | 1/7 | 5/7 |
| Structured local | 7/7 | 0/7 | 0/7 | 7/7 |

Both Gemini prompts selected Rack evidence for an implicit Dock request
and answered an ambiguous device question. The structured path could
use a trusted caller's device context when supplied, and abstained when
that context was absent. The two Gemini prompts received identical
question, firmware and excerpts within each pair. Their citations were
exact in 11/11 and 12/12 claims respectively. Correctly quoted excerpts
can still be irrelevant to the requested device. No case had a scope
violation or security stop. Hosted generation over ranked evidence and
independent semantic review remain outstanding.

Grounding consumed 33 generation attempts with 29 successful responses,
two timeouts and two HTTP 429s. The success responses reported 9,380
input tokens. The ledger reserved 70,128 input tokens across all 33.
Successful provider-wire p50/p95 was 0.959/4.869 seconds (29 samples).
The final shared ledger contained 347 attempts including 273 unchanged
original rows. The milestone consumed 74 attempts across retrieval and
grounding. Expected actual spend on the existing Free tier is $0.
An independent billed total is unavailable.
[Combined grounding and ledger evidence](../evaluation/model-quotas-r1/hosted-grounding-combined.json)

## Verification and next decision

All 341 locked tests passed, including isolated model budgets, Pacific
rollover, RPM and TPM reservations, quota cooldown, historical-ledger
migration, known external usage, restart and checkpoint behavior, and
consumer HTTP v1 compatibility. The deterministic evaluation gates,
mocked hosted and offline browser checks, static replay, and non-root
ARM64 container smoke passed.

Keep dense as default and device-aware RRF with clause selection disabled
as the retrieval challenger. Keep structured grounding experimental.
Confirm current Flash-Lite project quota and available capacity before
resuming the outstanding pairs from the existing checkpoint. The
repeated 429s take precedence over modeled local headroom.
