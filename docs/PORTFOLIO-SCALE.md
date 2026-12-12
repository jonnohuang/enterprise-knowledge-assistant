# Portfolio-scale knowledge release

Evidence Desk serves **374 public support documents and 794 searchable passages** in the expanded offline profile. Choose Wix Customer Support or Enterprise Technical Support for IBM Atlas and Open Liberty. Both offer guided and independently typed questions, cited evidence, original source links and abstention. The public recorded demo and the smaller regression fixture remain available. [Expanded review manifest](../data/portfolio-scale/expanded/review.json) · [Source notices](../data/portfolio-scale/expanded/data-notices.txt)

```sh
./scripts/start-demo.sh --scale
```

Open the launcher’s loopback URL and stop with `./scripts/stop-demo.sh`. Startup prepares the pinned environment and builds an immutable local SQLite index. [Developer Quick Start](QUICK-START.md)

## Source rights and coverage

| Source | Served documents | Selection and rights |
| --- | ---: | --- |
| WixQA | 250 | 243 licensed Help Center articles plus seven original EKA summaries. Accounts, bookings, commerce, content, design, domains, integrations and marketing. |
| NVIDIA TechQA-RAG-Eval / IBM | 5 | Five existing original technical summaries. No new IBM Technote text or user questions. |
| Open Liberty documentation | 119 | First-party deployment, configuration, access, observability and troubleshooting excerpts. CC BY-ND 4.0 with exact source locations and author attribution. |

The official WixQA publisher places the 2024-12-02 English Help Center snapshot under MIT and requests attribution to Wix.com AI Research. The pinned 53,743,863-byte knowledge-base object matched SHA-256 `46b852c60b85fb1828e7c6118bb56ba796eba99120a6b69c6b984c06e1c5e1fe`. The inventory reviewed 6,221 rows and found 2,093 eligible metadata candidates. Exact article-body parity with the older GitHub mirror was not established. The 243 added notes use the official object, and the original seven notes retain their earlier provenance. None of the Wix question splits were acquired. [Official WixQA card](https://huggingface.co/datasets/Wix/WixQA/blob/d662dc42479c14e202eccd832f8c4b66a035c4cc/README.md)

The official NVIDIA training object's Git ID `cb60dbfb37a3810dab50493035ffecd0cd862c25` matched the verified mirror. NVIDIA declares Apache 2.0 for its release. IBM's site terms grant limited access and display, and the IBM Research record confirms the corpus includes real forum questions. These records do not establish a right to copy or send individual Technotes to a third party. The release excludes the raw questions, document archive and new verbatim Technote passages. The five previously reviewed EKA factual summaries remain. [Official NVIDIA card](https://huggingface.co/datasets/nvidia/TechQA-RAG-Eval/blob/0b5bbc84b7f07d6d09d063130e90b716d8d4a32a/README.md) · [IBM terms](https://www.ibm.com/legal/terms) · [IBM TechQA research](https://research.ibm.com/publications/the-techqa-dataset)

Open Liberty provides additional enterprise technical coverage with an explicit documentation license. Of 123 downloaded, hash-verified support and reference pages at commit `00579539f4a1ee4e28bb790447ed117f68bb30ce`, 119 supplied useful public passages within the selection limits. EKA renders individually cited excerpts verbatim, with headings and source line ranges. The documentation covers the pinned upstream snapshot. Product versions should be checked against each source during real use. The corpus stops at 374 documents given the rights and quality findings. [Pinned Open Liberty license](https://github.com/OpenLiberty/docs/blob/00579539f4a1ee4e28bb790447ed117f68bb30ce/LICENSE)

## Rebuild and review

Rebuild the release from the checked-in reviewed notes. The command screens the text, verifies content hashes and notice metadata, deduplicates and chunks the documents, and publishes a versioned SQLite index. A subsequent build can pass `--reuse` with a verified earlier release. The fictional restricted fixtures stay local in the smaller test profile.

```sh
eka_release_dir=$(mktemp -d)
uv run --locked python -m src.eka.portfolio_scale build \
  data/portfolio-scale/expanded/review.json data/portfolio-scale/expanded "$eka_release_dir/release"
uv run --locked python -m src.eka.evaluate_scale "$eka_release_dir/release" \
  --cases evaluation/portfolio-scale/expanded-questions.json
uv run --locked python -m src.eka.portfolio_scale_live review "$eka_release_dir/release"
```

For source review, use owner-only scratch with external capture disabled. Fetch only the pinned Wix KB object. Run `src.eka.prepare_wix_release` with that object, the seed review manifest and `src/eka/portfolio_data` to generate the screened staging collection. It checks the full object hash, selects topical Help Center articles and excludes conversation formats, sensitive text, outside links, duplicate bodies and out-of-scope records. It normalizes whitespace and preserves row identifiers.

Retrieve the pinned Open Liberty recursive tree through the GitHub API and keep only eligible AsciiDoc files, bounded to 600–48,000 bytes, from `modules/ROOT/pages` and the top-level configuration and feature reference pages. Use the pinned GitHub raw URL path for each file. Run `src.eka.prepare_liberty_release` with the saved tree, source cache and staging collection. This verifies source blobs and selects discrete first-party paragraphs with provenance and notices. Compare the results with the committed manifest and reviewed guide. The captured provider eligibility labels describe the proposed processing scope. Activation requires a new grant. [Pinned Wix KB object](https://huggingface.co/datasets/Wix/WixQA/resolve/d662dc42479c14e202eccd832f8c4b66a035c4cc/wix_kb_corpus/wix_kb_corpus.jsonl) · [Pinned Open Liberty tree](https://api.github.com/repos/OpenLiberty/docs/git/trees/00579539f4a1ee4e28bb790447ed117f68bb30ce?recursive=true)

## Local evidence

The 16 expanded engineering questions covered both scenarios, multi-source responses, missing constraints, product and version mismatches, and exact citation reopening over HTTP v1. The initial run matched 13. It cited a generic email campaign article for a widget threshold, missed the two-part DNS answer, and answered a question about an unrelated product. The scale profile now checks named product phrases, recognizes more timing and responsibility wording, and ranks passages that directly cover the requested mechanism ahead of incidental mentions. All 16 then matched. Sparse Recall@5 was 0.955, and MRR@5 was 0.882. The seeded and synthetic results remain in the historical evidence record. The expanded cases guided defect correction. A separate, independently phrased live assessment remains pending. [Expanded per-case evidence](../evaluation/portfolio-scale/expanded-local-evidence.json) · [Seed and synthetic evidence](../evaluation/portfolio-scale/local-evidence.json)

The private profile uses Gemini Embedding 1, authorized hybrid retrieval and Gemini 3.1 Flash-Lite selection over up to five screened passages. The application checks support and renders exact cited text locally. Both guided and free-form input use the same pipeline. Keyword scope can miss unusual paraphrases. Capitalization and documentation gaps can also affect local support checks. Keep the separate R3 safety limitations and the earlier Wix guarantee failure in view. Browser, safety, spending and authorization checks used local or recording transports. [R3 safety evidence](SAFETY-R3.md) · [Historical R2 live results](CUSTOMER-LIVE-R2.md)

## Paid activation boundary

Official paid Standard Gemini rates were verified at **$0.15 per million embedding input tokens, $0.25 per million Flash-Lite text input tokens and $1.50 per million Flash-Lite output tokens including thinking**. The stable model pages give a 2,048-token embedding input limit and 65,536-token generation output limit. The proposed campaign reserves at twice the published rates, counts wire bytes with a framing allowance, and keeps the full output limit plus the 512 visible-token allowance. The largest document reservation is 1,744 input tokens. Indexing all 794 passages before compatible reuse or retries reserves at most **$0.2590128** in input accounting under the proposed rates. A generation can hold **$0.198144** for output before its input. [Official Gemini pricing](https://aistudio.google.com/docs/pricing) · [Gemini 3.1 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) · [Gemini Embedding 1](https://aistudio.google.com/docs/models/gemini-embedding-001)

The paid terms limit content use and retain bounded safety and legal logging. The general Google API submission terms must also be checked before binding the proposed Open Liberty passages. The general terms page still requires `developers.google.com:443` access. If its submission rights are incompatible with CC BY-ND, keep that material offline and rebind a permitted subset before dispatch. The dedicated Paid Tier 1 project `gen-lang-client-0921835702`, prior credential association and existing project-console quotas remain the reference. Confirm current billing, credit eligibility, project state and quota before activation. [Paid Gemini terms](https://aistudio.google.com/docs/terms#data-use-paid) · [Google API submission terms](https://developers.google.com/terms#b_submission_of_content)

The read-only shared ledger shows 117 paid attempts, $0.41184 reported-use accounting and $1.58416 held, for **$1.99600 total accounted**. The original $5 window is unchanged and previously closed grants remain historical. A separately approved $10 cumulative ceiling would leave $8.00400 of arithmetic headroom. Quote-specific rates and attempt phases are recorded atomically. An interrupted index build reuses successful vectors in its owner-only packet cache. Uncertain holds remain counted. The runtime preserves single flight, expiry, revocation, consent, destination checks and unauthenticated denial.

The current **proposed** full packet is `1591369a32b4e60bd4d31db5923802e4dcc6006b03b6d90fb181b86856776f5f`. Release SHA-256 is `da6c8d6666f9a2eb54e2636b72b85d5cd6839b972b04a2b0da9b35b5e6dab1d5`, and the ordered chunk digest is `1c60ee06139a37213885294c3f0a8deb6e8b8ec90be905207a45fd01b70530cb`. There is no active scale grant. The proposed window is up to 72 hours after the agreed start, with up to 814 indexing attempts, 70 engineering attempts and a separately protected 64 owner attempts. Reserve $2 of cumulative headroom for the owner phase. These are limits for retries and exploration. Stop once roughly 20–30 representative engineering questions cover both workflows and material defects are closed. Keep synthetic safety and authorization probes on recording transports. The exact scope, named access, dates, project confirmation and cap require one new grant.

After authorization, set the approved `EKA_SCALE_RELEASE` and `EKA_SCALE_SUBJECT` inside `eka-dev`. Register the compiled allowance with `python -m src.eka.portfolio_scale_live register`, then build `"$EKA_SCALE_RELEASE/live.db"` with `build-index`. Use `--reuse` for a verified prior live index. Serve using `EKA_PROVIDER=gemini-portfolio-scale` and `EKA_SCALE_PHASE=engineering` through the scoped Mac loopback route. Verify independent live questions, answer completeness, model identifiers, citations, abstention and actual usage. Start the separate owner phase only after successful engineering verification. Revoke when done. Cloud provisioning awaits separate approval. [Private forwarding and shutdown procedure](CUSTOMER-LIVE-R2.md)
