# D1–D6 Gate 2 engineering handoff

[EAEP implementation authorization](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7853711628) · [Approved design](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7853647817)

The published development branch is `codex/eka-4-grounded-intelligence`. The executable for this handoff is the commit containing this report. It derives from closeout checkpoint `e1bdcbce7d63d5e78fde5b8df6b242e13b266dcc` and has runtime SHA-256 `dbb608e9b21e49ab4a0744fc0f466a9690268c5b1b12f1409c091f659d9331bf`. Engineering used the existing `eka-dev` sandbox, CPython 3.14.10, uv 0.13.13 and LlamaIndex Core 0.14.26. The locked dependency files were preserved.

## Design and implementation

| Area | Changed code and evidence |
| --- | --- |
| D1 framework retrieval and context | [Pipeline](../../src/eka/framework_pipeline.py) preserves the dense and sparse arms, native single-query reciprocal-rank fusion and exact node identity. The LlamaIndex postprocessor keeps permitted whole nodes in fusion order if both actual wire envelopes fit. Synthesis uses the framework's canonical render and repeats exact context and wire checks before dispatch. |
| D2 natural-language synthesis | [Grounded contracts](../../src/eka/framework_grounded.py) and the [recovery engine](../../src/eka/framework_recovery.py) use the actual LlamaIndex `SimpleSummarize` bridge to request prose or steps with claim-level exact anchors. The Chromium fixture rendered a coherent five-day onboarding explanation and reopened its authoritative citation. |
| D3 verification and outcomes | The [guarded recorder](../../src/eka/framework_recording.py) serializes a separate verification request containing every selected passage, exact anchor ranges and ordered claim IDs. The verifier returns support, relevance, applicability and coverage decisions. Only accepted claims can reach the final authorization and citation check. Insufficient and conflict outcomes carry no generated message, eliminating the prior partial/message mismatch. Cases cover foreign anchors, absent quotes, rejected or missing decisions, conflict, context overflow, deadline and revocation. |
| D4 useful partials and self-service | [Question policy](../../src/eka/framework_profiles.py) limits record questions to reviewed read-only procedures. The browser showed cited Workday or checkout guidance with an access limitation. The Wix compound request returned the supported portion while the unsupported price claim was withheld. A delivery question without a reviewed procedure abstained with the access limitation. |
| D5 public security question handling | [Screening](../../src/eka/safety.py), [outbound guard](../../src/eka/knowledge_anthropic.py) and [Gemini binding](../../src/eka/knowledge_gemini.py) apply the same narrow whole-question rule at request and wire boundaries. The credential-bearing variant was denied before recording. Source passages and generated claims still use the existing content screen. |
| D6 customer UX and EWA | The [browser](../../src/eka/ui/ui.js), template and stylesheet add Clear question, prominent feedback, independent capacity counters and measured recording details. [API](../../src/eka/api.py) retains the v1 response body and adds an advisory outcome header for the new scope. Chromium and TCP bearer each reopened an authorized citation from the normal CLI application. |

[CLI](../../src/eka/demo.py) selects an explicit `--framework-grounded-recording` source. The file maps exact SHA-256-identified request bytes to synthetic responses. Missing recordings fail closed. The new scope cannot start with a paid wire. The [Vertex adapter](../../src/eka/framework_vertex.py) reuses the regional endpoint, exact embedding request, prediction version and vector-shape checks in the recording path. Its existing paid path uses those same functions. The runtime and testing flags leave both paid-grant pins unset.

[Changed-path inventory](SHA256SUMS) · [Architecture amendment](../../ARCHITECTURE.md) · [Authorization instructions](../../AGENTS.md) · [Quality gates](../../QUALITY-GATES.md) · [EWA contract](../../docs/EKA-EWA-INTEGRATION.md)

## Executed evidence

The authenticated browser and bearer tests used the reviewed 3,677 GitLab and 470 Wix Vertex records. The original migration provenance SHA-256 is `f70ba90a371dd2454be7e21c49b385891b8095fdc483e1cb38c9ea3e59fe2a27`. Index hashes were `614edb8c621e1efb90f940a1682ba229bb915129bbf82398ab91a5375e67cde0` for GitLab and `6346ea868b202301700a38fc20ebc5065caf9751979752309bff88b41d7200eb` for Wix. The owner-tested checkout remains at `6bde382080a70974aca6af94113034ca493b27e9`. Its admission and shared ledger hashes still match the closeout evidence.

The integration test observed one invocation each of `QueryFusionRetriever`, `ApplicabilityFilter` and `SimpleSummarize` on the successful browser path. The browser and bearer read-only entry points used real admission, SQLite reservations, stage predecessor checks, exact endpoint and payload validation, response decoding, settlement and publication guards. Test fixtures supplied synthetic vectors and drafts through the guarded recording boundary. The positive traces match intended, rendered and offered identities. The controlled tight-envelope check retained a smaller whole-node subset in the original fusion order. The oversized verification case settled its prior two stages and withheld the answer before a verification reservation.

Chromium exercised normal `demo serve` startup, sign-in, scoped consent, synthesis, citation opening, measured details, separate usage counters, Clear question, input rejection feedback and revocation. A separate normal CLI bearer listener confirmed partial response and reopened a citation over TCP HTTP v1. All ran with loopback enabled and external egress denied.

**Checks.** 234 focused tests passed in one run, and two additional boundary tests passed against the same application source. Ruff, JavaScript syntax, the offline uv lock check and the redacted change scan passed. Test execution used the version-matched native virtual environment. The existing Starlette TestClient deprecation warning appeared. Earlier development checks exposed and corrected a result-publication variable collision and fixture issues. The final suites and running-process checks supersede those development diagnostics.

For reproduction, set `EKA_REVIEWED_DATA` to the approved local assets directory. Run the following under a credential-free Linux user and network namespace with only loopback enabled, using the existing locked environment.

```sh
python -m pytest -q tests/test_framework_grounded.py tests/test_safety_acceptance.py \
  tests/test_framework_pipeline.py tests/test_framework_vertex.py \
  tests/test_vertex_generation_binding.py tests/test_vertex_owner_preparation.py \
  tests/test_consumer_fixtures.py tests/test_portfolio_http_v1.py tests/test_api.py
```

The final checks recorded 28 query admissions and refused one additional request before admission. All 54 reservations started and reported usage, comprising 22 embeddings, 20 syntheses and 12 verifications. Two additional fixture preparation queries recorded six stages. The capacity boundary fixture seeded 23 query rows and did not dispatch for them. The [redacted execution evidence](EXECUTION.json) includes encoded request digests, authoritative IDs, wire sizes, timings, query statuses and reconciliation across reservations, admissions, starts and reported usage. These are synthetic accounting units. Earlier diagnostics used separate disposable ledgers. External inference and real charges were zero.

## Remaining boundaries

Gate 2 independent technical assurance has not run. Synthetic verifier decisions establish application behavior under known responses. Live provider compliance, correlated generator/verifier errors, semantic quality across the full customer corpus and usefulness of additional self-service topics still require evaluation under applicable authority. The existing Wix snapshot supported checkout verification, and reviewed delivery tracking evidence was absent for the tested arrival question. No general inference about the live Vertex model follows from these recordings.

The D1–D6 gate covers the dedicated offline recording scope. A future paid activation will need separately approved three-stage runtime accounting, reservation reconciliation and live verification. The historical paid schemas, grants and settlement records remain evidence. D7, A-05 private materials, hosted installation, main promotion and deployment were outside this assignment. Formal semantic and owner product acceptance remain open.
