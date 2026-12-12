# Portfolio-scale knowledge release

Evidence Desk can build and serve a versioned corpus of reviewed support notes locally. The current release contains the existing **12 public factual summaries** across Wix Customer Support and IBM Enterprise Technical Support. It has zero passages approved for outbound processing under the expanded policy. A separate private scale profile has been rehearsed with recording transports. The existing small customer fixture, historical live results and the recorded demo retain their own evidence. [Seed review manifest](../data/portfolio-scale/seed-review.json) · [R3 safety evidence](SAFETY-R3.md)

## Source coverage and rights

| Source | Pinned inventory | Review queue | Confirmed for the local release |
| --- | --- | ---: | ---: |
| WixQA, Wix.com AI Research and the Wix Help Center | 6,221 filenames, 3,472 eligible metadata candidates | 250 | 7 previously reviewed support notes |
| NVIDIA TechQA-RAG-Eval and underlying IBM Technotes | 496 distinct context filenames in the training split, including 488 standard Technote IDs | 250 | 5 previously reviewed technical notes |

The Wix queue covers accounts, bookings, commerce, content, design, domains, integrations and marketing. The NVIDIA queue includes data, middleware, monitoring, operations and other product families. Topic hints support review triage. Confirm the product, procedure, version and relevance in the original source before publishing a summary. [Aggregate census and queue digest](../evaluation/portfolio-scale/source-census.json)

The official WixQA card at `d662dc42479c14e202eccd832f8c4b66a035c4cc` declares MIT for the release, explicitly includes the English Wix Help Center knowledge-base snapshot, and asks users to cite Wix.com AI Research. The Wix mirror reports `NOASSERTION`. The official knowledge-base file is a single 53,743,863-byte object with published SHA-256 `46b852c60b85fb1828e7c6118bb56ba796eba99120a6b69c6b984c06e1c5e1fe`. Its signed download redirect still requires sandbox approval for `us.aws.cdn.hf.co:443`. The official object could not be compared with the mirror in this checkpoint. None of the Wix question splits were downloaded.

The official NVIDIA card at `0b5bbc84b7f07d6d09d063130e90b716d8d4a32a` declares Apache 2.0 and commercial and non-commercial usage. Its published `train.json` Git object ID is exactly the verified mirror training blob ID `cb60dbfb37a3810dab50493035ffecd0cd862c25`. The stand-alone document archive has distinct provenance and was left alone. The linked IBM TechQA repository returned HTTP 404. IBM source terms and the original IBM research record require separate sandbox access. Permission to copy individual IBM Technotes or send them to a third party remains unresolved. Prefer reviewed original summaries of permitted public technical facts. For a sustained IBM coverage gap, check explicitly licensed first-party support documentation or use clearly marked original fictional support knowledge with its own acceptance cases. The 12 local notes remain the only cleared corpus in this checkpoint. [Pinned WixQA card](https://huggingface.co/datasets/Wix/WixQA/blob/d662dc42479c14e202eccd832f8c4b66a035c4cc/README.md) · [Pinned NVIDIA card](https://huggingface.co/datasets/nvidia/TechQA-RAG-Eval/blob/0b5bbc84b7f07d6d09d063130e90b716d8d4a32a/README.md)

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

After the CDN approval takes effect, download the single pinned Wix knowledge-base object and pass it to the same inventory command as `--wix-official "$eka_review_dir/wix-kb.jsonl"`. Keep the body, approval responses and selected source review files private.

```sh
curl -fsSL --max-filesize 53743863 \
  'https://huggingface.co/datasets/Wix/WixQA/resolve/d662dc42479c14e202eccd832f8c4b66a035c4cc/wix_kb_corpus/wix_kb_corpus.jsonl' \
  -o "$eka_review_dir/wix-kb.jsonl"
```

The official-input path checks the whole object's size and SHA-256, ignores feature requests and known-issue records, screens public article text, deduplicates, and emits only source IDs and hashes for a balanced review queue. It reports independent exact-match results against the pinned GitHub mirror. A Wix note from the official revision also records its official row ID. The package carries the original source URLs, representation and license notices for reviewed records.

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

The separate private profile requires consent, a named campaign, a release containing only provider-reviewed passages, and live SQLite vectors built through the exact document embedding policy. Both guided and typed questions use the same local topic and input checks and route to Gemini Embedding 1, authorized hybrid retrieval and Gemini 3.1 Flash-Lite evidence selection. The application verifies the selected excerpts and checks whether they cover the question before rendering exact source text. Keyword scope may miss unusual paraphrases or admit unrelated text with common terms. Corpus matching, authorization, redacted screening and exact request checks apply independently. Browser citations link to the authorized source while HTTP v1 retains its shape. Restricted fixtures have no outbound eligibility. The candidate has no active allowance for this profile.

The read-only historical ledger recorded 117 attempts, $0.41184 in reported-use accounting and $1.58416 in unresolved holds, for $1.99600 accounted and $3.00400 arithmetic headroom under the historical $5 cap. R2 is revoked. This change made zero provider calls and did not mutate the ledger. At two 800-byte ASCII passages per document, 100 documents project 200 document embedding attempts and $2.376 in conservative input reservations. The 500-document planning case projects 1,000 attempts and $11.88 before reuse, retries and question embeddings. A single generation can require $1.32096 in reserved output before its input. These are application reservations. Current Gemini billing and actual token usage need separate verification. The 51 historical successful embedding calls had a 238 ms median and 335 ms observed p95. [Historical live and accounting record](CUSTOMER-LIVE-R2.md) · [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)

The revised ceiling is **$10 cumulative**, including $1.99600 already accounted, for up to $8.00400 of arithmetic headroom under a newly bound campaign. The application leaves every legacy row at its original rates and stores model-specific rates with each new reservation. It retains unresolved holds, the existing single-flight lock, and the full model-output and thinking bound plus visible tokens. An unexpected usage report keeps the conservative hold or increases accounting and stops further spending. The private profile can reserve attempt and monetary capacity for the owner independently of indexing and engineering. Live grants can be revoked in the shared ledger even after the window closes.

Current official Gemini pricing is still behind the sandbox approval for `ai.google.dev:443`. Cloud Chat reported $0.15 per million embedding input tokens and $0.25 per million generation input tokens, with $1.50 per million generation output tokens including thinking. Using twice those figures for planning only gives $0.3564 for 1,000 embedding reservations at 1,188 bounded input tokens each and $0.198144 for one maximum generation output hold before input. Independently verify the current tariff and the approved paid project's configuration before binding the rates in a grant. Model limits come from the existing private record. Availability and billing status still require confirmation for the new campaign. [Official Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing)

After source review, build the exact live-eligible release and run `python -m src.eka.portfolio_scale_live review <release>`. Bind the printed packet and corpus/chunk digests with the candidate SHA, the dedicated project and approved credential route, dates, model prices, public question rules and phase-specific limits. Base indexing on the exact unreused chunks and bounded retries. Plan approximately 20–30 meaningful engineering questions across both scenarios, then protect an owner exploration allowance based on measured cost and remaining evidence gaps. Reuse prior safety tests and use recording transports for unsafe, revoked, changed and unauthenticated input. Stop when important customer workflows and boundaries are verified. Local engineering and one guided owner acceptance session precede any cloud execution.

When the exact allowance exists, set `EKA_SCALE_RELEASE` to the reviewed release and `EKA_SCALE_SUBJECT` to the approved reviewer within `eka-dev`. With the existing shared ledger configured, `python -m src.eka.portfolio_scale_live register` registers the allowance. Build a fresh database inside the release with `python -m src.eka.portfolio_scale_live build-index "$EKA_SCALE_RELEASE/live.db"`. The optional `--reuse` takes a verified prior live index, including the compatible historical six-source index. For local engineering use `EKA_PROVIDER=gemini-portfolio-scale`, `EKA_SCALE_PHASE=engineering` and the live database with the existing development launcher. Switch to the separately bounded `owner` phase only after accepted engineering results. Use the existing private Mac loopback forwarding and session instructions. Revoke with `python -m src.eka.portfolio_scale_live revoke` when done. [Private browser forwarding and shutdown](CUSTOMER-LIVE-R2.md)
