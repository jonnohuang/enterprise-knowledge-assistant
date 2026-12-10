# EKA 3.1 retrieval experiment

EKA baseline `2b817e431bf058dcfb288fbd56e22745ed0bca27` was verified against
remote `main`. The supplied EAEP baseline is
`1969340b55082f5756a4977b2f2e9bbafae2919c`, revision `2026-12-10-EKA2-R16`,
under `EAEP-2026-12-10-EKA-DEV-STANDING-R1`. This experiment used local
synthetic data, zero external inference requests and $0 in inference spend.

## EKA 2 diagnosis

The hosted development run scored 19.5/20 case-equivalents in macro
recall@5 and covered 23/25 required fact groups in delivered citations.
The `moss-handoff` question needed evidence from returns for packing
and dispatch for routing. The top five omitted one required source and
the generated response abstained, so it cited 0/2 groups. The public
summary does not identify the missing source's rank. Aggregate recall
concealed a consequential loss on a two-source answer.
[Development labels](../evaluation/hosted-r1/development.jsonl) ·
[Hosted evidence](../evaluation/hosted-development/evidence/summary.json)

The frozen holdout recorded two wrong-device handoff citations. Exact
citations passed 27/27 and the single engineering review supported 24/27
claims. A current, authorized citation can refer to an irrelevant device.
The recorded review establishes a relevance failure at the answer
boundary. It does not establish whether retrieval omitted adequate
alternatives in both cases, or whether the generator selected the wrong
ones from a sufficient shortlist. The historical aggregate and reviewer
notes were used for diagnosis. Fixture authorship and ranking settings used
the new development data only. [Frozen holdout summary](HOSTED-DEVELOPMENT.md#frozen-holdout)

## Design

- All three strategies use the same current vector build and the same
  authorized, firmware-applicable candidate SQL. The trusted principal
  selects the tenant and group policy. The publication joins require an
  active document, its current version and its effective policy.
- Sparse ranks the eligible excerpts with FTS5 BM25. The transient
  in-memory index keeps document frequencies and length statistics
  inside the same eligibility boundary as the hits. It works with the
  existing read-only corpus connection and requires no schema migration.
  Indexed text and queries use the same normalized Unicode terms, keeping
  joined technical identifiers such as `CX-18.4` intact. Up to 32 distinct
  terms are quoted and joined by OR, with the MATCH expression bound as a
  parameter. Original excerpts retain their citation text and line ranges.
- Dense uses the accepted exact cosine score. RRF sums `1/(60 + rank)`
  across lists, using ranks starting at one. For top five it consumes at
  most 20 hits per list, with a maximum of 50 when a caller requests more.
  All score ties use ascending chunk ID. The corpus scan and creation of
  the eligible FTS5 table still depend on eligible corpus size.
- All strategies use the same evidence IDs within a build. The build
  fence rejects corpus or index changes during ranking. The existing
  evidence revalidation checks the current build, access and firmware at
  the delivery boundary. Sparse requires a compatible published build for
  this experiment and performs zero query embedding calls.

Dense is the runtime default. Strategy selection is confined to the trusted
Python retrieval interface and the experiment CLI. FTS5 is required only
for sparse and RRF.

## Reproduction

```sh
uv run --offline --locked python -m src.eka.evaluate_retrieval --pilot --repeats 10 --check
uv run --offline --locked python -m src.eka.evaluate_retrieval --repeats 10 --check
```

The [checksummed development fixtures](../evaluation/retrieval-r1/fixtures.sha256)
contain 25 fictional documents and 18 cases, with 13 answerable cases,
17 required evidence groups and four multipart cases. They include near
identifiers, neighboring devices, paraphrases, missing facts, conflicting
firmware applicability and forbidden scope. Both tenants have an Oriole
document under the same logical ID. The fixture digest is
`bebb9e2637627955541826e0e2b32a7478cc273a732d6a6f341b3338c63d27dc`.

Each case uses identical question, principal, firmware, index and k across
strategies. A required group scores when its labeled document and excerpt
anchor are both present. Macro recall averages the fraction of groups found
per answerable case. Group coverage pools those same groups across cases.
Wrong-device hits are returned excerpts from a different device as labeled
for device-specific cases, divided by all returned excerpts. Cases without
a target device contribute no wrong-device hits. The runner checks
retrieved scope against the fixture and corpus and revalidates evidence
against the build. It fails on scope violations with `--check`.

The six-case pilot ran first. All strategies covered 3/5 groups and
completed 0/1 multipart cases. Dense returned 17/30 wrong-device hits,
sparse 11/30, and RRF 10/30. The shift in irrelevant hits justified running
the remaining 12 preauthored cases. Ranking parameters and labels were
fixed for the comparison.

## Full development results

| Metric | Dense | Sparse BM25 | RRF |
| --- | ---: | ---: | ---: |
| Macro group recall@5 (case-equivalents) | 11/13 (84.6%) | 11/13 (84.6%) | 11.5/13 (88.5%) |
| Required evidence groups covered | 14/17 | 14/17 | 15/17 |
| Complete multipart cases | 2/4 | 2/4 | 3/4 |
| Wrong-device hits / returned hits | 42/87 | 25/76 | 29/87 |
| Authorization violations / returned hits | 0/87 | 0/76 | 0/87 |
| Cases with authorization violations | 0/18 | 0/18 | 0/18 |
| Warm retrieval p50 / p95 (ms, 180 samples per strategy) | 0.327 / 0.348 | 0.463 / 0.497 | 0.653 / 0.702 |

Measurements use Linux ARM64, CPython 3.14.10, SQLite 3.46.1 and the
64-dimensional `eka-hashed-tokens` profile v1. Each case and strategy
gets one untimed warmup and ten timed calls, rotating strategy order.
Latency includes provider execution when applicable, shortlist creation,
ranking and the final freshness check. It excludes the corpus/vector
build and the evaluator's delivery revalidation. BM25 creates its
eligible FTS5 table inside every timed call. Historical hosted timings
include network behavior outside this measurement.

In [the machine-readable comparison](../evaluation/retrieval-r1/development-results.json),
each case has ranked excerpts by document and line span, required group
ranks, and changed ranks relative to dense. A null rank is outside the top
five. Of 17 required groups, 10 rose and one fell with sparse; 12 rose and
one fell with RRF. The unchanged counts were six and four, respectively.
There were no new top-five group misses relative to dense.

| Case | Dense ranks | Sparse ranks | RRF ranks | Observation |
| --- | --- | --- | --- | --- |
| Oriole benchtop | —, 3 | —, 1 | 3, 1 | RRF recovered the separate power-isolation excerpt. |
| Oriole dispatch handoff | —, 2 | —, 1 | —, 1 | All missed the materials-segregation source. Each returned four wrong-device excerpts. |
| Oriel handoff | 2, 3 | 5, 1 | 3, 2 | Sparse moved the routing evidence to the last available slot. |
| Oriole firmware 4.2 recovery | 3 | 1 | 1 | Sparse and RRF promoted the applicable recovery. The 4.7 recovery was ineligible. |
| Oriole warm-up paraphrase | — | — | — | All missed the stabilization schedule. |

## Limits and verification

This is a small, authored development set using a hashed-token adapter.
The measured improvement is one additional evidence group. A relevance
gain for hosted embeddings, larger corpora or real users remains
unmeasured. The experiment scores retrieval only, so a missing-evidence
case may return related text without receiving credit for abstention.
The per-request FTS5 build avoids stale persistent keyword state and
cross-scope statistics at the cost of rebuilding it over the eligible
corpus. Large-corpus latency and resource use remain unmeasured.

The regression tests cover rights changes during ranking, stale builds,
version replacement and deletion, same-ID cross-tenant documents, forged
principals, group denial, firmware mismatch and query syntax treated as
literal terms. Ranking and scores are compared against a physically
pruned database to detect ineligible documents influencing BM25.
An adoption decision requires independent review and a fresh comparative
holdout. This increment ends at the tested experiment.
