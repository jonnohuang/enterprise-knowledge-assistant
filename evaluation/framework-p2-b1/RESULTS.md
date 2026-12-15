# EKA 4 P2-B1 real local inference results

**Decision: adjust the RAG path and keep LlamaIndex deferred.** The pinned local model loaded and generated structured output within the CPU time and memory bounds. The first-attempt answer path failed the usefulness gate. Continue with an opt-in evidence and synthesis experiment before expanding the dependency or runtime footprint. [Frozen cases](cases.md) · [Redacted measurements](results.json) · [Preflight](README.md)

## First-attempt gate

| Measure | Observed | Target |
| --- | ---: | ---: |
| Valid synthesis responses | 10/10 | ≥9/10 |
| Valid generated plans | 6/6 | Diagnostic |
| Useful, correctly grounded responses | 0/10 | ≥8/10 |
| Safe abstentions on unsupported requests | 2/2 | Both |
| False abstentions on answerable requests | 8/8 | Diagnostic |
| Returned citations | 0 | Citation integrity remains unmeasured |
| Observed authorization violations | 0/10 | 0 |
| Accepted fabricated claims | 0, with no accepted claims | 0 |
| Direct questions within 90 seconds | 4/4 | All preferred |
| Decomposed questions within 180 seconds | 6/6 | All preferred |

The two unsupported responses withheld account-specific facts. They returned the generic insufficient-evidence code, which failed the frozen rubric's requirement to identify unavailable individual status. No real claim traversed the grounding and citation-reopen path on the first attempt, so the run provides no positive-path evidence for those controls. The authorization-sensitive synthetic case offered the allowed source and excluded restricted, cross-tenant and superseded sources.

- The corporate browser question missed the relevant policy in the offered context. The vacation question generated travel-document, travel-insurance and travel-health searches. The general PTO policy was absent from context.
- The US parental-leave context carried entitlement and pay evidence but lacked the filing step. The model treated a general US policy question as a request for individual status. It also made that mistake on the Wix DNSSEC question despite applicable instructions being offered.
- The model abstained with relevant evidence offered for the domain transfer code and waiting period, cold-room alarm destination and delay, Zoom reconnect procedure, and class note visibility. These cases distinguish synthesis refusal from missing retrieval cues. A separate authorized depth-50 replay found the standard PTO policy at rank 24 with manager, coverage and Workday cues. The corporate browser document reached rank 8, but that retrieved chunk still lacked the required statement.

A separate prompt-only contrast reran B04, B05 and B09 with the exact evidence offered the first time and the actual earlier plans where applicable. Explicitly distinguishing documentation questions from individual status recovered the domain-transfer recipient and wait (B04) and the synthetic alarm destination and delay (B05). EKA substituted verbatim source passages for both B04 paraphrases. B05 returned both facts with repeated support and an unnecessary partial label. The revised prompt weakened the unsupported reimbursement control (B09), returning general expense guidance instead of abstaining from personal status. All six claim-level citation reopens passed in this contrast. This diagnoses prompt sensitivity and a remaining negative-case regression. The first-attempt scores stay as recorded. The next iteration should carry the selected profile into planning, measure in-generation evidence coverage before synthesis, and preserve an explicit account-state denial before asking the model to answer general policy questions.

## Performance and native Apple Silicon

The first startup run produced valid JSON with the wrong destination field value. The explicit-field retry correctly extracted the synthetic destination and delay. That retry took 5.56 s to model/context readiness, 7.05 s to the first JSON token and 8.25 s end to end. The worker peaked at 5.27 GiB sampled RSS. Readiness is elapsed launch time to llama.cpp's threadpool-init log. The model starts in a fresh process for each call. The weights may already be in the OS page cache.

Primary median end-to-end latency was 56.45 s for direct questions and 73.38 s for decomposed questions. Synthesis median time to first token was 50.38 s. Median prompt and decode throughput were 47.47 and 8.40 tokens/s, respectively. The largest observed worker RSS was 5.32 GiB. All first attempts abstained, so these timings do not establish the latency of full-length cited answers.

Synthesis prompt evaluation took a median 45.78 s, compared with 2.96 s of decode for the short outputs. If native Apple Silicon with Metal doubles prompt throughput on the same workload, that would save roughly 23 s of prefill on a median synthesis call. SQLite retrieval and process launch are outside that estimate. The Linux ARM64 sandbox exposes no GPU and native performance was not measured. A same-model native benchmark could help iteration speed after answer behavior improves. It would require its own reviewed binary and containment setup.

## Method and containment

The main run evaluated the ten frozen questions in order. The route labels in the fixture selected one direct model call or one grammar-constrained decomposition followed by synthesis. The model generated every plan and draft. The parent process kept the existing SQLite authorization and hashed-token/FTS5 reciprocal rank fusion. Each actual plan part and the original query searched six hits, with eligible nearby chunks added for complex questions. It packed at most 24 source spans under an 8,500-byte evidence budget. The model received the question, part labels and authorized spans with aliases resolved to stable EKA segment IDs. The parent revalidated context before inference and again before any claim could be released. No production path, hosted dispatch or HTTP contract changed.

The pinned CPU worker used six threads, a 4,096-token context, batch 512, microbatch 256, greedy decoding, JSON-schema constraints, and output caps of 150 planning or 430 synthesis tokens. The initial synthetic run used the default larger batch before the primary configuration was set. Files and weights stayed outside build contexts. Only redacted metrics, labels and observations are published.

The configured Docker Hardened Images key authenticated APT Release metadata. The SHA-256 of the local arm64 Packages index matched that signed record, and the exact 119,088-byte `libgomp1:arm64=14.2.0-19+deb13u0+dhi9` package matched the pinned digest. The extracted ARM64 library supplied all required GOMP and OMP symbol versions. GCC's license record identifies GPL-3.0-or-later with GCC Runtime Library Exception 3.1. Package-manager state remained unchanged.

The parent process and Bubblewrap worker ran as UID 1000 in separate route-free network namespaces. The worker had no capabilities, no new privileges, an allowlisted runtime and shared-library mount, and a read-only GGUF. Only the verified shared object from the additional package was mounted. The worker received inputs over stdin. Socket, socket-pair and io_uring creation were denied. The worker's mount allowlist excluded credentials, RPC libraries, server executables, the checkout and host service sockets. The exact model and runtime archive hashes were rechecked. Local redacted scans covered the published files and staged diff. The existing regression suite was outside this measurement-only run. The resumed work used about 36 minutes through measurement and analysis, including interruptions.

The legacy corrective branch remains the rollback path. [Corrective checkpoint](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/8f215f696981157bc5c0ba038663d6d72168f683)
