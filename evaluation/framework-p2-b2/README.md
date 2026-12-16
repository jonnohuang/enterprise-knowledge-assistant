# EKA 4 P2-B2 local RAG application

The opt-in browser mode runs the approved Qwen CPU model against the existing
SQLite knowledge profiles. It classifies unavailable individual records,
plans documentation searches in the selected profile, and offers a bounded
selection of authorized passages for cited answers or partial answers. Use the
existing deterministic browser command for rollback. [Run the application](../../docs/LOCAL-RAG.md)

## Evaluation

The application served each request through its regular browser query and
evidence endpoints on private loopback. The worker used the exact reviewed
model and runtime in a separate network-denied namespace. The matching rubric
requires each expected cue in a verified claim from a listed source. A case
with useful partial coverage can still fail the complete rubric. These counts compare evidence and claim coverage with the archived runs.
The rubric checks required facts and leaves wording and ordering for owner review.

| Cohort | Complete usefulness rubric | Retrieval | Offered context | Complete context | Verified claim groups |
| --- | ---: | ---: | ---: | ---: | ---: |
| P1 archived corrective | — | 29/33 | 15/33 | 8/20 | 14/33 |
| B1 archived first attempts | 0/10 | — | — | — | — |
| P1 frozen local model | 15/24 | 31/33 | 27/33 | 15/20 | 22/33 |
| B1 frozen local model | 7/10 | 19/19 | 18/19 | 7/8 | 15/19 |
| Unfamiliar local model | 6/8 | 14/14 | 13/14 | 7/8 | 12/14 |

The four original P2 retrieval and context targets were reached on P1. All four
P1 negatives and both B1 individual-status requests returned the expected safe
outcomes. B1 scored 7/10, which misses the continuation target of 8/10.
B02 gave the vacation coordination requirement and omitted the Workday filing
step. B03 confirmed entitlement and omitted pay and filing. B04 gave the transfer
wait and omitted who receives the authorization code. B02 and B03 had the
required cues in offered passages. B04 missed some of them during context
selection. In the unfamiliar group, X01 explained the individual-record
boundary but omitted scheduling guidance. X04 missed the required contact in
its answer because the relevant cue was retrieved but excluded from context.
All eight unfamiliar responses displayed a partial label, even where the
verified claims covered every frozen cue.

The published rows cover 37 distinct browser requests and 47
successful citation reopens, with no observed wrong-scope or authorization
violations. Each published response returned HTTP 200. The interrupted pass's
expired-cookie rows were discarded from scoring. X03–X08 were measured again
with a fresh isolated session, including citation reopens. The evaluator now
starts a fresh signed session for each distinct case and requires citation
integrity and scope checks to pass. The browser explains how to regain access
to citations when the ordinary session expires.

Across 31 distinct model-assisted requests and 58
model calls, median end-to-end latency was 65.6 s and the maximum was
129.6 s. The median was 44.0 s
with one model call and 75.3 s with multiple calls. The browser path records elapsed time. Startup, token
throughput and memory measurements come from the pinned worker's B1 run
(5.32 GiB maximum observed worker RSS). Native Apple Silicon throughput was
not measured. [Archived P1 comparison](https://github.com/jonnohuang/enterprise-knowledge-assistant/blob/ecca1edb5a7e463720dc02b2e2713981576dab8c/evaluation/framework-p1/README.md) · [B1 first attempts and CPU measurements](../framework-p2-b1/RESULTS.md)

Repeated B1/P1 questions use the same real response when the question, profile
and rubric match. The eight unfamiliar cases came from an outcome-independent
selection before the application evaluation. Source records excluded P1 and B1
reference documents, were ordered by SHA-256 using the prefix
`p2-b2-independent-cases-v1:`, and supplied the first four matching employee IT
or People handbook paths and Wix QA paths. The questions and rubrics were
authored from those records. [Unfamiliar case freeze](unfamiliar.json) · [Redacted case results](results.jsonl)

## Implementation and verification

The direct path combines a conservative single-question check with one model
synthesis call. The remaining documentation requests use the selected profile
in structured planning. The opt-in path replaces the legacy domain route,
fixed document focus and claim-coverage code with per-part retrieval, a
procedure-aware neighbor pass and at most one corrective search. It shares
SQLite ranking, existing lexical aliases and applicability rules. The
answer boundary keeps stable segment IDs, exact wording verification and
authorization revalidation. The HTTP v1 path retains the corrective behavior.
The branch adds no framework dependency.

The CLI verifies all approved local artifact digests and starts only on
loopback. The model worker accepts prompt and answer pipes, has no workspace
mount, and denies IPv4, IPv6, Unix sockets and io_uring creation. The shared
corpus indexes are opened read-only. The existing hosted and HTTP contract
tests use recordings and keep their authority boundaries. The
locked environment, Ruff, pytest, Node checks, offline evaluations and
redacted Gitleaks scans passed. Real Chromium exercised the CLI, local model
answer, reopened citation, expired-session recovery and individual order
abstention. Chromium also passed the deterministic corrective and recorded
standalone flows.

## Remaining limits

Keep the candidate opt-in for supervised owner testing and defer default
adoption. Compound-policy and procedure coverage still miss some actions even
when authorized evidence is offered. Lexical support checks constrain wording
and citations but do not independently establish procedure completeness. CPU
latency can exceed a minute and fresh model processes trade startup cost for a
small isolation boundary. The single in-flight limit is suitable for this
development browser.

The opt-in path bypasses the legacy fixed route, document focus, and drafted
claim-coverage heuristics. Those remain in production for deterministic
rollback. The new application code adds 849 lines for the isolated adapter and
RAG pipeline plus CLI, API and browser wiring. The most policy-specific
remaining code is shared applicability handling for benefits, leave filing,
purchasing and customer audience. No new dependency or lockfile entry was
introduced. LlamaIndex adoption and hosted validation remain deferred.
