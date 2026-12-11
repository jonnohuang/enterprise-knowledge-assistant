# EKA v1.0 portfolio candidate

## Customer discovery and scope

The design assumes a support agent who has a ticket open and has to decide what to tell a customer. The agent needs the next relevant check, a source they can share or verify, and a clear handoff when the documentation is incomplete. A support lead needs the same answer to respect group boundaries. These are discovery hypotheses for the portfolio scenario.

| Discovery question | Design response | What a pilot could measure |
| --- | --- | --- |
| Which repeat tickets take the longest to verify across help articles? | Start with domain connection and launch troubleshooting, then show how to inspect two sources in one answer. | Time from opening a ticket to finding a usable cited answer. |
| What does an expert need to reproduce an enterprise troubleshooting step? | Keep the whole reviewed passage, identify its source and version, and make each citation independently retrievable. | Whether a reviewer can reproduce the first diagnostic step from the cited evidence. |
| What should agents do when a question concerns a missing metric or a restricted handoff? | Show an explicit abstention and leave the next decision with the agent. Scope the escalation example by group and recheck access on citation reads. | Unsupported answers, useful handoffs, and unauthorized disclosures. |

The design targets support teams answering from a maintained knowledge base. The table is a plan for discovery interviews and pilot measurement.

## Demonstration

1. **Customer Support**. Choose **Name servers or pointing?** and open each citation. Wix manages DNS in one case and the current DNS host manages it in the other. The domain registration can stay in place. Choose **Ask for a downtime guarantee** to see the boundary of the curated evidence.
2. **Enterprise Technical Support**. Choose **Triage an index failure and verify a search**. Follow the IBM Atlas indexing and search citations independently. Choose **Investigate a missing DataPower metric**. The corpus contains an IBM monitoring note for a different product, and the answer abstains.
3. **Access**. In the offline Enterprise Technical Support scenario, choose **Route an escalation handoff** as the support agent. Open **Access demo**, select **Escalation lead**, and repeat the question. Open the source. Returning to the support agent clears the displayed answer, and the previously obtained citation returns 404 under that agent's authority.

![Mobile Enterprise Technical Support workflow showing an abstention and a support handoff](images/mobile-abstention.png)

An interview can start with the customer job, demonstrate the first workflow and then explain the three release decisions. SQLite gives the portfolio a reproducible index and policy boundary. Exact excerpts make each answer checkable. The small deterministic guide trades broad question coverage for predictable offline demonstration. The earlier hosted profile makes the opposite coverage trade-off and missed its abstention floor. [EKA 3 experimental evidence](PORTFOLIO-RELEASE-CANDIDATE.md#one-pass-frozen-holdout)

## Sources and reproducibility

| Scenario | Guided questions | Reviewed packet |
| --- | ---: | --- |
| Customer Support | 7 | 7 original EKA fact summaries of distinct WixQA corpus articles, including related connection and transfer documents |
| Enterprise Technical Support | 7 | 5 NVIDIA TechQA-RAG-Eval support-document excerpts, including a MySQL monitoring distractor, and 1 explicitly fictional role fixture |

Pinned public GitHub mirrors supplied the source inputs. Direct Hugging Face requests continued to return the sandbox's approval response after the owner acknowledged approval. Direct upstream revision parity remains unverified. The [source notices](../src/eka/portfolio_data/data-notices.txt) identify mirror commit IDs, the individual Wix article files and NVIDIA context IDs, and include NVIDIA's Apache 2.0 terms. The Wix evidence contains newly authored factual summaries. The technical evidence uses selected Apache-licensed IBM Technote passages with local headings. There are no forum conversations, personal examples or credentials in the published packet. Local citation lines refer to the curated document in this repository.

SQLite scopes candidates by tenant and group before ranking. The offline guide recognizes the included question wording with case and whitespace normalization. All reviewed passages required for a question must be present as current authorized hits and match their pinned excerpt digests. The response rechecks those passages. A custom question can abstain even if it is topically similar. The curated scenario checks measure scripted workflow correctness. They do not measure general semantic retrieval quality.

The browser replay uses the same renderer and 13 recorded offline outcomes. Capture excludes the group-restricted exercise. [Replay build](PAGES-PREVIEW.md)

## Release-stage verification

The rendered README was reviewed in Chromium. The customer problem, the
published replay link and the candidate Quick Start link are in the opening
section. Direct access to the published site's hostname required sandbox
approval. The GitHub Pages API confirmed the existing public deployment at
`d57a0f710cd67ebdddef7049e19637ec19a997fb`. The candidate replay was exercised
locally under a project subpath. The first-time acceptance time targets informed
the walk-through. They are unmeasured with external visitors.

Chromium 158 exercised the offline and recorded customer workflows, including
keyboard activation, the two-citation answer in each scenario, focus on opening
and leaving evidence, the missing DataPower metric and a 390 px viewport. The
offline flow also verified escalation access and a 404 from the previously
opened evidence URL after switching back to the support agent.
[Desktop capture](images/customer-support-evidence.png) · [Mobile capture](images/mobile-abstention.png)

On Linux ARM64, the clean-checkout launcher downloaded pinned CPython and
packages and initialized the index automatically. A separate clean bootstrap with
an incompatible uv on PATH downloaded and checksum-verified uv 0.13.13. The
launcher used a free loopback port, returned ready, dispatched the URL to a test
desktop opener and stopped the tracked process. Native macOS launch for this
candidate remains unverified.

The deterministic workflow checks verified 11 supported public questions,
two public abstentions and 14 exact citations. The offline access exercise
adds one role-dependent question. All 349 tests, locked dependency consistency,
Ruff checks and the deterministic evaluation commands in Readiness passed locally.
Chromium also passed the legacy offline, legacy replay and mocked hosted checks.
The Linux ARM64 offline image passed the existing non-root build and smoke at
`sha256:71364e0b8decabf595cabef00128db0b5a6edcbbbdba9e1954649a312da93301`.

EKA 4 follows EAEP handoff `2026-12-11-EKA3-R17` as supplied with the
assignment. EKA main `2b817e431bf058dcfb288fbd56e22745ed0bca27` was verified as
an ancestor of the starting candidate `803a0820fcbc08e959bd006f7b62dd54cfcd3204`.
The candidate stays on `codex/eka-4-portfolio-release`. The published Pages
site continues to serve the earlier synthetic demo.
