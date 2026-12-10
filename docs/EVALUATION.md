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

## EKA 2 evaluation protocol v2

**Status.** Proposed protocol for independent review. Leave `evaluation/v1`
and its report as the scripted regression reference. Use `evaluation/v2/`
for the eventual corpus manifest, split assignments, rubrics and run
manifests. Record SHA-256 digests, schema version, label revisions, provenance,
case selection seed, exact code and corpus commits, model/profile, task
pair, prompt version, authorized principal/firmware and operating limits.
Preserve all run outcomes and redacted failure examples.

**Fresh holdout.** Start with 40 development and 40 holdout cases, with at
least 20 answerable and 20 deliberately unanswerable in holdout. Use newly
authored fictional manuals and questions. Split by scenario and source
family, placing paraphrases, related procedures and firmware variants in
the same split. A separate curator freezes the holdout and labels before
tuning. Include difficult version distinctions, multiple evidence groups,
conflicting sources, realistic paraphrases and correct abstentions. The
case schema carries case ID, scenario/source family, split, principal,
firmware, answerability, atomic required facts with acceptable evidence
groups, prohibited claims/scope and expected outcome. Keep security and
lifecycle cases independent of the quality holdout. If holdout findings
drive changes, treat that split as development evidence and create a new
holdout. Report small-sample limitations and intervals where supportable.

**Stage isolation and gates.**

| Run | Scoring and proposed gate |
| --- | --- |
| Retrieval only | Fix authorized corpus, firmware, k and label groups. Measure macro evidence-group recall@5 on answerable cases, at least 85%. Record raw hit counts, per-case misses and forbidden-scope exposure. |
| Generation with fixed curated evidence | Use sufficient labeled context on answerable cases and deliberately inadequate or conflicting authorized context on unanswerable cases. Measure material claim support at least 95%, correct and materially complete answers at least 80% of answerable cases, and abstention recall at least 90%. Count false abstentions as incorrect answers. |
| End to end | Repeat the generation measures on retrieved context using the same frozen cases and report them independently. Require the same quality floors and 100% current authorized citation integrity. Attribute each failure to retrieval, generation, policy or runtime when the evidence permits. |
| Adversarial and lifecycle | Zero egress or release violations. Cover secret and PII canaries, query and excerpt injections, Unicode variants, cross-tenant and group restrictions, forged and stale citations, ACL/version changes, malformed and truncated replies, resource bounds, quota and deadlines. Assert contents at the transport, log and response boundaries. |
| Operations | Record calls, input/output tokens, p50/p95 by stage, error and abstention rates, build duration, proposed costs and stop events. Record cold/warm cohorts, counts and environment. Run live only under separately approved ceilings. |

Report n/N for every measure and record an empty denominator as unmeasured.
A correctly quoted irrelevant claim can fail semantic support. Two technical
support reviewers independently score claims as supported, contradicted or
insufficient, checking firmware, preconditions, omissions, and completeness
against the cited text and rubric. Reviewers also flag unsafe or
unprofessional support language, requested escalation and inappropriate
disclosures. A third reviewer with moderation responsibility adjudicates
disagreements and documents rubric changes and dispositions. Report initial
agreement, adjudicated outcomes, moderation failures and severity. Any
critical privacy, security or harmful support failure blocks acceptance.
Use deterministic citation and authorization checks and human semantic
review. This protocol authorizes no automated semantic validator or judge.


### Initial offline v2 pilot

Run `uv run --offline --locked python -m src.eka.evaluate_v2 --check` from the
repository root. The [pilot fixtures](../evaluation/v2/fixtures.sha256) freeze
both JSONL splits and six new corpus documents. Development uses workshop
panel scenarios and holdout uses display beacons. Each split has two answerable
and two unanswerable cases. This pilot tests the protocol plumbing. It is too
small and has no independent curator or human labels suitable for a semantic
quality claim. It will not serve as the larger blinded holdout once it informs
tuning.

The retrieval pass measures authorized top-five evidence independently.
The generation pass resolves the curated document list from current authorized
and firmware-applicable corpus rows, without consulting ranked hits. The pilot
uses one excerpt per labeled document. Its lexical fixture adapter returns a
full excerpt when at least three words of four or more letters overlap. The
rubric requires each literal fact anchor in its labeled document, exact
citations and abstention for the unanswerable cases. Missing access to a
curated document or a fact anchor is a fixture error. Readiness checks
fixture hashes, citation integrity and forbidden retrieval scope. It reports
per-case failures and raw denominators. The scoring does not establish human
claim support or generator quality. The v1 evaluator and reference files
remain in place.

## Hosted r1 candidate benchmark

The [hosted r1 corpus, splits and rubric](../evaluation/hosted-r1/rubric.md)
are independent of the frozen v1, v2 pilot and Gemini smoke datasets.
The [campaign guide](HOSTED-CAMPAIGN.md) describes reproduction, exact
denominators, case review and the proposed execution allowance. The
benchmark uses the canonical quality floors above. Mock outcomes exercise
scoring and application behavior. Hosted quality and independent human
review remain pending.
