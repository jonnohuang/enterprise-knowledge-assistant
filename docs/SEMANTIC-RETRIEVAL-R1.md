# EKA 3.2 semantic retrieval and evidence reranking

This branch starts from Cloud Chat's accepted EKA 3.1 checkpoint
`ad128ab6d418d023188cd98e97738e9b0a59b4d6`. It preserves the accepted EKA 2
baseline and frozen evaluations and uses the same checksummed
retrieval-r1 development cases. Dense remains the application default.
[EKA 3.1 report](RETRIEVAL-EXPERIMENT-R1.md) ·
[Fixture checksums](../evaluation/retrieval-r1/fixtures.sha256)

## Hosted status

The read-only preflight on December 10 Pacific time found **7 of 280**
standing development attempts available. A fresh six-case paired pilot
requires at least **29 attempts** before retries, comprising 23 document
embeddings and six query embeddings. The existing hosted index shared zero exact
approved excerpts and zero approved chunk identities with the new corpus.
The preflight stopped before creating the experimental index or contacting
Gemini. The shared ledger still had 273 reservations, and the EKA 2 index
checksum was unchanged. Actual provider attempts, including metadata and
generation, were **0** and actual inference spend was **$0**. Gemini
retrieval quality, token use and network latency are unmeasured.
[Preflight evidence](../evaluation/semantic-retrieval-r1/hosted-preflight.json)

The runner uses `gemini-embedding-001` at 768 dimensions through the existing
sandbox credential route and shared development transport. It retains the
transport's six-second pacing, single in-flight reservation, retry and
circuit rules. Only exact checksummed fixture data is approved. The
separate index publishes the eligible materials from the development
corpus. One active document belongs to an audit group held by none of the
fixture principals and is excluded from document embedding. The superseded
document remains ineligible. Each question is approved for its exact
principal and firmware, and each retry checks the same current build before
dispatch. The provider receives approved text and the retrieval task.
Ranking, firmware/ACL evaluation and answer selection take place locally.

The shared ledger lives under the existing owner-only
`~/.local/share/eka/eka23-development` directory. The experiment uses a
separate `retrieval-r1-semantic/index.db` under that directory, reuses the
validated document index between phases and makes one embedding call per
case across all ranking methods. Each run reports its own ledger
reservations, excluding unrelated traffic. With enough remaining allowance
for the pilot plus possible retries, use the existing Free-tier project
under `EAEP-2026-12-10-EKA-DEV-STANDING-R1`.

```sh
uv run --offline --locked python -m src.eka.evaluate_semantic_retrieval --gemini --split pilot
```

Use `--gemini --split remaining` only after the paired pilot produces a
worthwhile difference and enough quota remains for the 12 remaining
queries and possible retries. The existing index is required for that phase.

## Paired offline results

```sh
uv run --offline --locked python -m src.eka.evaluate_semantic_retrieval --split pilot --repeats 10
uv run --offline --locked python -m src.eka.evaluate_semantic_retrieval --split development --repeats 10
uv run --offline --locked python -m src.eka.evaluate_sparse_scaling
```

Dense, BM25 and RRF at depth 20 reproduce the EKA 3.1 top five. Deep RRF
uses up to 50 candidates per component. A subsequent depth-eight
diagnostic exercises actual candidate truncation on this small corpus.
The device method adjusts deep
RRF ranks by eight places when a single repeated catalog title prefix is
mentioned in the question. Evidence with an unclassified prefix remains
eligible. The multipart method adds local clause coverage using up to 12
of the device-ranked candidates. It gives distinct clauses a chance to
contribute matching excerpts and preserves original evidence IDs. The
rankers consume only current, revalidated excerpt data. Fixture labels
enter only the evaluator. The catalog prefix and conjunction rules are
heuristics and depend on source titles and question wording.

The six-case offline pilot found 3/5 groups in dense, BM25 and both RRF
variants, 4/5 with device reranking and 3/5 with multipart selection.
Device reranking finished the single multipart case and reduced wrong-device
hits from 17/30 to 3/30. This difference justified running the rest of the
development set offline without further parameter changes.
[Pilot results](../evaluation/semantic-retrieval-r1/offline-pilot.json)

| Full development, 18 cases | Macro recall@5 | Groups @5 | Complete multipart | Targeted wrong-device hits | Judged relevant hits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dense | 11/13 | 14/17 | 2/4 | 42/85 | 14/62 |
| BM25 | 11/13 | 14/17 | 2/4 | 25/74 | 14/55 |
| RRF, 8 per list | 11.5/13 | 15/17 | 3/4 | 28/85 | 15/62 |
| RRF, 20 per list | 11.5/13 | 15/17 | 3/4 | 29/85 | 15/62 |
| RRF, 50 per list | 11.5/13 | 15/17 | 3/4 | 29/85 | 15/62 |
| Deep RRF + device | 12/13 | 16/17 | 4/4 | 16/85 | 16/62 |
| Deep RRF + device + multipart | 11.5/13 | 15/17 | 3/4 | 18/85 | 15/62 |

Targeted wrong-device rates count returned excerpts only from cases with
device-confusion labels. Judged relevant hits use the exact labeled
evidence anchors and use only answerable cases in the denominator. Other
hits are unjudged. Macro recall averages group recall over the 13
answerable cases. There were 0/18 cases with authorization violations for
each method. Depth eight retained 15/17 required groups in its pool.
Expanding to 20 recovered 17/17 candidate groups with unchanged top-five
coverage. At most 19 eligible chunks were available for any case, so depth
50 imposed the same effective limit as 20. Against
dense, device reranking gained two top-five groups, lost zero, moved
13/17 group ranks up and four stayed unchanged. The multipart method
gained one group and lost zero against dense, but lost one group that
device reranking had recovered. Per-case ranks and pools are recorded in
[the full development evidence](../evaluation/semantic-retrieval-r1/offline-development.json).

The Oriole dispatch routing excerpt ranked 13th with dense, seventh with
BM25, and tenth with either RRF depth. The device signal moved it to fifth.
The clause stage moved it back to sixth. Competing text shared the
question's generic dispatch terms, while the relevant section used
materials-segregation language. The warm-up excerpt ranked ninth with
dense, tenth with BM25, eleventh with RRF and seventh with the device
signal. The excerpt's “thermal stabilization after energizing” wording
has little lexical overlap with “settle when I turn it back on.” The
warm-up miss is a shortlist ordering problem on these fixtures, and its
behavior under Gemini remains unknown.

On Linux ARM64 with CPython 3.14.10 and SQLite 3.46.1, the full offline
comparison included 180 samples per stage. It took 2.619/4.230 ms p50/p95
for all methods together, including full candidate revalidation.
The local device step took 0.040/0.074 ms and clause selection 0.007/0.097 ms.
The shared dense and sparse component stages took 0.158/0.243 ms and
0.376/0.538 ms, respectively. These measurements cover the shared
comparison snapshot. Standalone production queries use a different path.

## Transient FTS5 scaling

Each size used one warmup and seven timed builds and queries on a bounded
corpus of synthetic excerpts averaging about 164 bytes. Construction
includes text normalization and insertion. The query uses three OR terms
and returns up to five results. SQLite page bytes are the in-memory
database footprint and omit process and SQLite allocator overhead.

| Eligible chunks | Build p50 / p95 (ms) | MATCH p50 / p95 (ms) | SQLite page bytes |
| ---: | ---: | ---: | ---: |
| 25 | 0.294 / 0.359 | 0.040 / 0.046 | 32,768 |
| 250 | 1.719 / 1.746 | 0.172 / 0.179 | 69,632 |
| 2,500 | 16.026 / 16.138 | 1.581 / 1.631 | 499,712 |
| 10,000 | 65.468 / 66.067 | 6.463 / 7.106 | 2,949,120 |

The construction stage dominated in this harness. Application corpus sizes,
latency budgets and concurrency would determine whether that cost matters
operationally. The experiment retains transient construction at these
measured sizes. [Scaling evidence](../evaluation/semantic-retrieval-r1/fts5-scaling.json)

## Verification and recommendation

The 313-test locked suite covered the existing v1 HTTP consumer contract,
Quick Start, corpus lifecycle and retrieval regressions. New end-to-end
mock transport tests verified 23 document plus six query reservations in
the pilot, 12 query-only reservations with the existing experimental
index, and zero dispatches on insufficient allowance. The request tests
also verify approved egress, stale-build rejection and exclusion of
superseded and inaccessible document text. Both prior deterministic
evaluation gates and the hosted-mock, EKA 3.1 and paired retrieval gates
passed. Chromium checked the mocked hosted and offline paths and static
replay. The offline ARM64 image smoke passed.

Keep dense as the application default. In the next authorized pilot,
compare it with BM25, 20-deep RRF, and the measured device-aware challenger
with clause selection disabled. Require evidence from the Gemini pilot
before choosing a challenger for independent holdout evaluation.
