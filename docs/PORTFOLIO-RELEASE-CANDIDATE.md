# EKA v1.0 portfolio release candidate

EKA v1.0 demonstrates a hosted or offline knowledge assistant with
authorization, cited excerpts, and abstention. Its target is a
single-developer portfolio. The candidate keeps SQLite, the existing
Gemini Embedding 1 profile, and the existing HTTP v1 interface.

The private hosted candidate uses **Gemini 3.1 Flash-Lite, the revised
evidence-selection prompt, and device-aware RRF with clause selection
disabled**. It uses the existing selector response format and exact
excerpt validation. The catalog-driven grounding path remains an
experiment. The public Quick Start and Pages replay retain their accepted
offline data and behavior.

## Development decisions

The interrupted curated grounding comparison finished all 21 cases.
It made 11 new generation calls for unfinished responses and reused
every previously saved success. On the full curated set, the existing
prompt completed 8/10 answerable cases and returned 4/12 false answers.
The revised prompt completed 7/10 and returned 5/12 false answers, with
the expected abstention reason in 7/11 cases versus 6/11. The structured
local path completed 9/10 with 1/10 false answers. These results measure
reviewed synthetic contexts and expose the prompt trade-off.
[Completed grounding checkpoint report](../evaluation/portfolio-r1/grounding-completed.json)

The same six representative questions, curated excerpts and revised
prompt were compared across models. Flash-Lite 3.1 results were reused.
Latency spans different quota conditions, and some reused responses had
different run-specific evidence IDs. Times include the local boundary
and, for reused results, any earlier pacing.

| Model | Paired cases completed | Complete answers | False answers / answered | Expected abstention reason | p50 / p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemini 3.1 Flash-Lite | 6/6 | 1/2 | 1/2 | 3/4 | 1.59 / 3.95 s |
| Gemini 3.5 Flash-Lite | 6/6 | 1/2 | 1/2 | 3/4 | 0.86 / 0.92 s |
| Gemini 3.8 Flash | 0/6 | — | — | — | — |

Both Flash-Lite models missed the device alias and answered the ambiguous
device name. The Gemini 3.8 metadata request succeeded, and its first
generation request returned HTTP 400. That arm stopped with five cases
unattempted. The sample gave no quality advantage for switching the
already exercised Flash-Lite model, so the model comparison ended there.
[3.1](../evaluation/portfolio-r1/model-31-reused.json) ·
[3.5](../evaluation/portfolio-r1/model-35.json) ·
[3.8](../evaluation/portfolio-r1/model-38.json)

The five-case retrieval-to-answer comparison replayed the already
measured dense and device-aware top fives from the existing Gemini index.
It resolved all evidence against the current authorized build and ran
the same live 3.1 prompt. It consumed ten generation calls and reused all
retrieval results. Device-aware RRF completed 3/4 answerable cases versus
2/4 with dense, and both abstained on the unsupported capability. RRF
recovered and answered the benchtop case. The dispatch handoff still
abstained with both required sources present. Device-aware RRF's case
p50/p95 after ranking was 1.129/1.220 s versus 1.006/1.100 s for dense.
The original full 18-case retrieval experiment and its 41 embedding
attempts are preserved. [Development comparison](../evaluation/portfolio-r1/e2e-development.json) ·
[Original retrieval measurement](../evaluation/model-quotas-r1/hosted-combined.json)

## One-pass frozen holdout

Configuration and fixture digests were committed at
`2b0314d37420c1a1642db94922abe6e305a0fb31` before dispatch. The fresh
portfolio set has eight answerable and eight unanswerable scenarios
from two distinct fictional source families. It was authored within
this work in a single-developer environment. Independent curation,
technical claim review by two reviewers, and adjudication remain open
under the established protocol. Held results did not drive tuning.
[Frozen configuration](../evaluation/portfolio-r1/freeze.json) ·
[Fixture protocol](../evaluation/portfolio-holdout-r1/README.md)

| Held metric | Result | Engineering floor |
| --- | ---: | ---: |
| Macro evidence group recall@5 | 8/8 case-equivalents | 85% |
| Complete answerable cases | 8/8 | 80% |
| Abstention recall | 7/8 | 90% |
| Exact current citations | 10/10 | 100% |
| Correct abstention reason | 6/8 | Diagnostic |
| Authorization violations | 0/16 | 0 |

The one false answer cited the ordinary firmware-specific restart
procedure for a question that asked about powered circuit-card removal.
The exact citation passed. It failed the request's material condition.
The missing-firmware request correctly abstained with a generic reason.
Paired case latency including the query embedding and revalidation
was 1.127 s p50 and 1.320 s p95 across 16 cases. All 43 requests
succeeded, comprising 11 document embeddings, 16 query embeddings and
16 generation requests. The abstention floor and independent semantic
acceptance remain release blockers for promoting the hosted profile.
[Held outputs](../evaluation/portfolio-r1/holdout-results.json)

## Spending and governance

The owner upgraded the dedicated Gemini project to Tier 1 with a $5
prepayment, automatic replenishment disabled, and eligible promotional
credits. The temporary $5 cumulative authorization includes credit
consumption and expires **December 12, 2026 at 2 p.m. Pacific**.
The standing transport uses the existing shared ledger. The owner-supplied
Tier 1 RPD/RPM/input TPM limits are unlimited/3,000/1M for Embedding 1,
150,000/4,000/4M for both Flash-Lite models, and 10,000/1,000/2M for 3.8
Flash. Single-flight execution and the synthetic egress checks remain in
force. The source-side budget and configuration are local to standing
development, separate from the public BYOK demo.

Each paid attempt atomically reserves input and maximum billed output.
Metadata confirmed a 65,536-token output limit for each generation
model. The budget uses that full allowance for potential thinking
plus the 512 visible-token cap. Complete provider input and
output-plus-thinking counts settle an attempt at conservative planning
rates of $10 per million input tokens and $20 per million output tokens.
The entire reservation remains held for uncertain, unreported and
failed attempts. A restart, retry, or quota error leaves existing
reservations in force. The runtime rejects new requests before the
cumulative cap or the owner deadline can be crossed.

The window recorded **75 attempts**, including four metadata calls.
Successful generation reported 19,562 input tokens and 2,984 output
tokens including thinking. Reported usage accounts for **$0.25530 at
planning rates**. Another **$1.46462** remains reserved, including the
rejected request and embeddings without returned usage. The total
accounted against the cap is **$1.71992**, subject to the conservative
rates. Public pricing access required a firewall approval, so no access
change was made. These figures are estimates and holds. Actual charges
and promotional-credit consumption remain unverified.
[Window and ledger evidence](../evaluation/portfolio-r1/spend.json)

## Demonstration and transition

For public viewing, use the existing replay or the offline Quick Start.
For a private owner demonstration during authorized operation, follow the
[standing demo setup](HOSTED-DEVELOPMENT.md#owner-sandbox-runtime-and-evaluation)
and export the candidate settings before starting the service.

```sh
export EKA_GENERATION_MODEL=gemini-3.1-flash-lite
export EKA_PORTFOLIO_RETRIEVAL=device
```

The private runtime retains approved synthetic questions, exact citations,
and the existing response contract. Paid dispatch remains fenced after
the window. The owner-only state directory preserves the comparison
checkpoints and separate holdout index for review. EKA 4 can proceed with
offline portfolio work and the measured candidate profile. Formal hosted
acceptance requires the abstention and independent-review gates to pass.

The local locked suite passed 347 tests, including transport budget and
expiry, checkpoint, scope, and HTTP v1 checks. Deterministic evaluations
and the Linux ARM64 non-root container smoke passed. The public demo
continues to use its own offline or BYOK path.
