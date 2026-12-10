# Evaluation and acceptance

Use self-authored synthetic documents and JSONL cases versioned with corpus manifests. Each case records case ID, split, synthetic principal, firmware, question, answerability, expected facts, acceptable evidence groups (any listed chunk/version can support each fact), required outcome and forbidden scope. Include paraphrases, malformed input, irrelevant matches, conflicting versions, unauthorized evidence, update/delete, and untrusted instructions embedded in documents. Keep 24 development and 16 held-out quality cases as initial proposed counts, with at least eight answerable and eight unanswerable in holdout. These 40 cases establish MVP functional coverage and initial quality. They are insufficient on their own for advanced comparative claims. Plan approximately 60–100 total cases for broader hosted baseline evaluation and consider 50–100 dedicated held-out cases for advanced retrieval comparisons. These are planning estimates, with final sizes based on coverage, observed variance and available labeling budget. Keep a separate deterministic security and lifecycle suite. Record dataset/labeled versions and seeds. Freeze holdout before tuning and retain failed runs.

| Measure | Definition and initial gate |
| --- | --- |
| Retrieval recall@5 | For answerable cases, fraction of labeled evidence groups hit in top five, averaged per case. At least 85% on held-out. |
| Citation integrity | All returned citation IDs resolve to the active authorized chunk and quoted ranges, and each claim has a citation. 100% deterministic gate. |
| Claim support | Human-reviewed supported material claims / all emitted material claims, at least 95%. Report n/N and failures. |
| Answer correctness | Correct and materially complete answered cases / all answerable cases, including mistaken abstentions. At least 80%. |
| Abstention recall | Correctly abstained / all labeled unanswerable cases. At least 90%. Report false abstentions separately. |
| Security and lifecycle | Zero cross-scope disclosures, forged citation acceptance, stale-version reads or policy bypass in deterministic coverage. Provider inputs and logs must also pass scope assertions. |
| Operational metrics | Per-stage and end-to-end p50/p95, errors, input/output tokens, index build time and estimated cost per request. Record sample size, cold/warm split and environment. Hard runtime bounds are enforced separately. Set hosted latency and spend gates after approved budget and measurements. |

CI merge gates use deterministic fake adapters, known-vector retrieval, contract cases and state transitions. Hosted quality runs are explicit later gates with approval and pinned provider/model/config where supported. Do not score missing denominators as passes. Calibrate any LLM judge against independently human-reviewed samples, report agreement and disagreements and use it as supplemental quality feedback. Security and authorization remain deterministic. Keep prompts, rubrics, raw synthetic failure examples and redacted aggregate results reproducible.

After the vector baseline passes, compare keyword-only (SQLite FTS5 candidate), vector and reciprocal-rank-fusion hybrid retrieval at identical k, authorization, corpus, generator and query set. Evaluate reranking as a separate paired experiment on the selected retriever with fixed candidate depth and measured cost. Tune on development only. Freeze metrics, improvement thresholds, quality tolerance and operational limits before opening the comparative holdout. Use a fresh held-out split after results influence tuning. Adopt only when deterministic security and authorization gates and all core gates pass and either (1) quality improves meaningfully within the predefined operational limits or (2) quality stays within the predefined tolerance and latency, cost or maintainability improves meaningfully. Predefine how each claimed gain will be measured. Report actual counts and denominators, paired improvements and regressions, paired effect estimates and uncertainty where supportable, sample-size limitations and representative failures. Retain the baseline when the comparison is inconclusive.

## Offline v1 baseline

The [acceptance report](OFFLINE-ACCEPTANCE.md#evaluation) records the frozen
splits, reproduction command, actual scores and failures. CI runs the
deterministic runner and checks citation integrity and forbidden scope.
Quality thresholds above apply to the corresponding measures when a
qualified adapter and human review are available. Mock fixture results
exercise application behavior and expose retrieval and scripted coverage gaps.
