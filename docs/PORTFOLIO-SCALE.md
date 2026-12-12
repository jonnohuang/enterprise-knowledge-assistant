# Portfolio-scale knowledge release

Evidence Desk can build and serve a versioned corpus of reviewed support notes locally. The current release contains the existing **12 public factual summaries** across Wix Customer Support and IBM Enterprise Technical Support. It has zero passages approved for outbound processing under the expanded policy. The existing small customer fixture, historical live results and the recorded demo retain their own evidence. [Seed review manifest](../data/portfolio-scale/seed-review.json) · [R3 safety evidence](SAFETY-R3.md)

## Source coverage and rights

| Source | Pinned inventory | Review queue | Confirmed for the local release |
| --- | --- | ---: | ---: |
| WixQA, Wix.com AI Research and the Wix Help Center | 6,221 filenames, 3,472 eligible metadata candidates | 250 | 7 previously reviewed support notes |
| NVIDIA TechQA-RAG-Eval and underlying IBM Technotes | 496 distinct context filenames in the training split, including 488 standard Technote IDs | 250 | 5 previously reviewed technical notes |

The Wix queue covers accounts, bookings, commerce, content, design, domains, integrations and marketing. The NVIDIA queue includes data, middleware, monitoring, operations and other product families. Topic hints support review triage. Confirm the product, procedure, version and relevance in the original source before publishing a summary. [Aggregate census and queue digest](../evaluation/portfolio-scale/source-census.json)

The Wix mirror reports `NOASSERTION`. NVIDIA's mirror includes Apache 2.0 for its dataset material, and the referenced IBM TechQA repository returned HTTP 404 on the approved route. Rights for individual underlying IBM documents remain unresolved. The official Hugging Face API and dataset cards returned sandbox approval responses, leaving upstream revision parity and permissions unverified. The 12 local notes are original factual summaries with attribution. Each proposed addition needs its own documented source and permitted uses before ingestion, redistribution or any external processing. [WixQA](https://huggingface.co/datasets/Wix/WixQA) · [TechQA-RAG-Eval](https://huggingface.co/datasets/nvidia/TechQA-RAG-Eval) · [Source notices and NVIDIA license](../src/eka/portfolio_data/data-notices.txt)

## Acquisition, review and publishing

The following commands reproduce the metadata queue from the pinned mirrors. Use an isolated, permission-restricted scratch directory with raw-source capture disabled. The NVIDIA file below is the single training object used for the inventory. Existing verified private caches can replace the two downloads. Only the aggregate census belongs in Git.

```sh
umask 077
eka_review_dir=$(mktemp -d)
curl -fsSL 'https://api.github.com/repos/maxijb/wixqa/git/trees/82d7651cd13ebaab0a40ebf0131808a0815bae04' \
  -o "$eka_review_dir/wix-tree.json"
curl -fsSL 'https://raw.githubusercontent.com/jokerbone2001/Nvidia-TechQA-RAG-Eval/70b97dfa590ca8fcbfdd6b19373fa46c4eb44e8f/data/train.json' \
  -o "$eka_review_dir/tech-train.json"
uv run --locked python -m src.eka.source_inventory \
  "$eka_review_dir/wix-tree.json" "$eka_review_dir/tech-train.json" \
  "$eka_review_dir/review-queue.json" --per-dataset 250
```

The inventory recomputes the Wix tree `82d7651cd13ebaab0a40ebf0131808a0815bae04` from mirror commit `d6c43383fb207c6ee30e79a60079f337f888d5ab` and NVIDIA training blob `cb60dbfb37a3810dab50493035ffecd0cd862c25`. It emits metadata and content hashes. The census hashes the canonical queue JSON before the final newline. Review candidates for currency, duplication, version specificity, actionable coverage and privacy. Skip conversations, records about individuals, customer or employer material, credentials and confidential material. Prefer original factual summaries where the source's terms permit that use. Use verbatim text only with documented rights. Reviewers record the source URL, pinned revision, source IDs and hashes, local note hash, title, product, topics, versions, permitted use, representation, attribution and privacy outcome. Retain the reason for each exclusion in the private review record.

Use the seed manifest as the input format. The builder normalizes reviewed text, checks the recorded hashes, re-runs safety screening, rejects duplicate sources and identical normalized bodies, and chunks using the existing Markdown ingestion path. The immutable SQLite snapshot has stable document IDs, content-bound version and chunk IDs, and tenant/group visibility. It can reuse compatible vectors when the tenant, document, visibility and chunk text match. A new snapshot omits removed passages. Similar summaries with different wording still need manual deduplication. The fictional restricted fixture is local-only.

```sh
eka_release_dir=$(mktemp -d)
uv run --locked python -m src.eka.portfolio_scale build \
  data/portfolio-scale/seed-review.json src/eka/portfolio_data "$eka_release_dir/seed"
uv run --locked python -m src.eka.evaluate_scale "$eka_release_dir/seed" --synthetic-scale
uv run --locked python -m src.eka.portfolio_scale serve "$eka_release_dir/seed"
```

Open `http://127.0.0.1:8076` and stop with `Ctrl+C`. The optional local profile lists topics from reviewed public documents and shows guided examples only when their nominated source documents are present. Guided and typed requests use the same authorized dynamic search and evidence checks. The browser can open each original source in a separate tab. Citation lines refer to the local notes. The standard developer launcher remains the fastest way to try the original curated workflow. A subsequent `build` can take `--reuse "$eka_release_dir/seed"`. [Developer Quick Start](QUICK-START.md)

## Verification and live acceptance design

| Offline set | Documents / chunks | Expected answers and abstentions | Sparse Recall@5 / MRR@5 | Loopback HTTP median / p95 |
| --- | ---: | ---: | ---: | ---: |
| Reviewed Wix and IBM seed | 12 / 12 | 10 of 10 | 1.000 / 1.000 | 12 / 16 ms |
| Synthetic near-neighbor fixture | 501 / 1,002 | 15 of 15 | 1.000 / 1.000 | 134 / 137 ms |

The reviewed seed covers single- and two-source support, an incomplete request, an unsupported guarantee, and product and version mismatches. The synthetic fixture tests ranking among similar operational identifiers, group restriction and tenant isolation. Initially a near-neighbor result supplied an answer for a restricted checkpoint. The local release now requires exact operational identifiers when the question includes one. Citation reopening returned exact evidence for all supported cases over real HTTP v1. Dense hashed-token Recall@5 was 0.800 on the seed and 0.071 on the synthetic fixture. This supports the use of SQLite sparse search for the optional offline profile on these bounded tests. Expanded real-source retrieval and independent semantic validation remain unmeasured. [Per-case results, HTTP latency and estimates](../evaluation/portfolio-scale/local-evidence.json)

For a larger reviewed release, select and label questions independently of the dataset questions, seeded guides and retrieval tuning. Pass `--cases /private/path/holdout.json` with a JSON list of objects containing `id`, `question` and `expected` document IDs. An empty expected list means the full request should abstain. Keep factual adjudication separate from exact document matching. Include both scenarios, paraphrases, similar irrelevant notes, single- and multi-source requests, overlapping product names, conflicting versions, incomplete support, unsupported requests, authorization and synthetic unsafe inputs. Record retrieval recall and rank, answer completeness, citation reopening, access changes, denied requests with zero provider dispatch, latency and shared ledger changes. Fix defects on a development set before the final untouched live pass. Owner acceptance follows completed engineering on the real corpus.

## Outbound policy and funding proposal

The first review wave targets up to 50 source-cleared notes per dataset, followed by additional notes from the same queues as rights and topical coverage allow. The release builder uses local embeddings. `python -m src.eka.portfolio_scale plan <release>` emits a release digest, an exact ordered chunk plan digest, the planned Gemini embedding shape and conservative reservation estimates. The current release hashes to `faadbeef7ad88c6e778030f64f2d72ccf4a396414aabd152edfd95e4ba00a201` and has zero eligible outbound embeddings.

The proposed local scope check combines named products and topic terms with R3 screening. It rejects mixed-topic clauses outside its known scope, but keyword overlap alone can miss unusual paraphrases or admit unrelated text with common terms. Treat it as an advisory signal. A separate reviewed campaign must bind the exact released chunks, hashes, named reviewer, approved Paid Tier 1 credential route, destination, both model identifiers, request shapes, expiry and revocation. Require explicit consent and local screening before query embedding. Validate every outbound passage against authorization and the active digest before provider dispatch, then revalidate selected evidence and screen output. Restricted fixtures have no outbound eligibility. The candidate provides planning only and contains no active expanded allowance.

The read-only historical ledger recorded 117 attempts, $0.41184 in reported-use accounting and $1.58416 in unresolved holds, for $1.99600 accounted and $3.00400 arithmetic headroom under the historical $5 cap. R2 is revoked. This change made zero provider calls and did not mutate the ledger. At two 800-byte ASCII passages per document, 100 documents project 200 document embedding attempts and $2.376 in conservative input reservations. The 500-document planning case projects 1,000 attempts and $11.88 before reuse, retries and question embeddings. A single generation can require $1.32096 in reserved output before its input. These are application reservations. Current Gemini billing and actual token usage need separate verification. The 51 historical successful embedding calls had a 238 ms median and 335 ms observed p95. [Historical live and accounting record](CUSTOMER-LIVE-R2.md) · [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)

Propose a **$25 cumulative inference ceiling**, including the $1.99600 already accounted, using the existing dedicated paid project and ledger. Index the first approved wave, measure reuse and indexing costs, and then size the next wave and a separately bounded set of at least 20 real live holdout questions. Set indexing quotas from the exact unreused chunks plus a bounded retry allowance and set question quotas independently of bulk indexing. Check headroom before each dispatch and stop on unresolved cost growth or forecast overruns. Preserve single flight, current reservation rates and output allowance, all previous holds, and the existing security, credential and billing boundaries. The exact packet, allowed operations, deadlines, quota and monetary limits require a new grant before any paid dispatch. Cloud provisioning remains gated on local engineering and owner acceptance.
