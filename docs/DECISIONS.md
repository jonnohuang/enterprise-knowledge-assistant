# Design decisions

| Status | Decision and rationale |
| --- | --- |
| Approved direction | Separate EKA/EWA applications and sandboxes. Hosted inference first. Provider and coding-agent independence. Advanced RAG, agents with MCP and shared evaluation/observability drive the portfolio. Cloud application packaging and portability remain in scope. |
| Selected for starter | Original Markdown and single fictional product reduce licensing and parser scope compared with real manuals or PDFs. Manifest-owned metadata and section-aware chunks preserve provenance. |
| Selected for baseline | Exact cosine over authorization-filtered SQLite candidates. Dedicated vector stores and external databases add services and operational overhead; reconsider after corpus or concurrency measurements. Keyword-only is an experiment and exact vector is the initial semantic baseline. |
| Selected for baseline | Same-origin static UI compared with a separate frontend or Gradio. Evidence presentation needs little client state and can ship with the API. |
| Selected for baseline | Independent fake embedding and generation providers before hosted adapter. This enables CI without credentials and exposes adapter assumptions early. |
| Selected for contract | Versioned HTTP API compared with shared databases or internal imports. Separate identity delegation and consumer fixtures protect independent delivery. |
| Selected for starter | Python 3.12 series, uv, FastAPI, Uvicorn, Ruff and pytest. Exact resolved versions require compatibility and advisory review on target Linux. No dependency download or installation in P0.7. |
| Selected for P0.9 alignment | Standard CPython 3.14.10 and uv 0.13.13 for macOS ARM64, Linux ARM64 and Linux x64. Keep managed runtimes and environment paths platform-local. The accepted 3.12 baseline remains in Git history. |
| Candidate | GCP Cloud Run first, external durable store where needed, AWS portability later. Keeping the demo local is the default until hosting authorization. |
| Open approval | Hosted provider/model pair, handling of inputs, approved quotas, rates and spend ceilings. Project-specific credential mechanism and scanner selection. App/cloud identity issuer and delegation, storage, region, cost, private ingress and cloud accounts. Permanent memory data policy, isolation and recovery. No action on paid or permanent integrations until individually approved. |

Historical reconciliation and course recommendations informed scope and boundary choices. References informed design and no course code, assets or fixtures were copied.

## EKA 1.2 corpus publication

SQLite is the approved local store for the synthetic demo. A document identity
is the pair `(tenant_id, document_id)` from the trusted manifest. Publication
upserts listed documents. Omission leaves a document in its current state.
An explicit deletion retires an existing identity permanently and removes
its stored versions and chunks. Deletion of an existing tombstone is a no-op
at the current generation. Superseded documents are ineligible for evidence
and can be reactivated by a later valid publication.

| Identifier | Semantics |
| --- | --- |
| Document version | Hash of the parser/chunker format, normalized body hash, and canonical provenance and applicability metadata (identity, path, title, source label, firmware). Stored chunk IDs bind this version to the tenant, document, format, heading and ordinal. ACL and lifecycle state live outside the version. The EKA 1.1 export keeps its accepted ACL- and state-sensitive snapshot IDs. Storage derives its own version and chunk IDs from the validated input. |
| Policy revision | Per-document monotonic integer. A new document starts at 1. Each effective visibility change appends a revision, including internal deny-all when appropriate. Content changes alone leave the revision intact. Superseded and deleted identities have effective deny-all. A transition between two states already at deny-all leaves the revision intact. |
| Publication generation | Persisted store-wide counter, starting at 0. A commit that changes effective visibility, a selected content version, lifecycle state, or identity set advances it once. A single update can advance it twice when both transactions change state. An unchanged replay leaves it intact, even with a different operator manifest label. This is a corpus generation. See the EKA 1.3 decision for index generations. |

The first transaction acquires SQLite's writer lock and compares the caller's
expected generation. For each existing live identity in the validated
manifest, it commits the intersection of current and requested visibility.
A requested supersession has empty visibility. An ACL replacement can revoke
one group immediately and grant another only after successful preparation.
The first transaction also advances a persisted attempt counter even when no
visibility changes. This supersedes in-flight writers that would otherwise
still match the public generation, including a prepared grant overtaken by a
restrictive retry.

Preparation reads and parses the bodies outside the write lock using the
same validated metadata. Keep the operator directory fixed for the run.
The final transaction checks the attempt counter and atomically publishes
the prepared versions, chunks, lifecycle states and final policies. A stale
attempt or failed final commit cannot install content or grants. A failed
preparation or final commit leaves the previous published content available
only under the committed policy intersection. Invalid manifests and stale
initial generations fail before entering this sequence. A deletion commits
its tombstone and invalidates pending publication in one transaction. A
manifest that tries to reuse a tombstone fails final publication, while
any valid restrictions on its other entries remain in force.

Read statements select candidates and evidence from a single SQLite snapshot
using the fixed server-side account's tenant and groups, the current
effective policy and the active document version. All unavailable evidence
returns `None`; a future authenticated HTTP reader maps it to the same 404.
An evidence ID binds a database namespace, the exact corpus generation and
the stored chunk ID. Any generation advance expires all previously issued
IDs, including IDs for unaffected documents. Reopening the same live file
preserves generation and IDs. Later grants and reactivation cannot resurrect
an expired ID. A concurrent read that already took its snapshot can finish
against that snapshot. A later response boundary must recheck the evidence.

Historical versions can occupy space until explicit deletion. Deletion is
logical removal from SQLite and gives no secure-erasure guarantee for pages
or backups. Reopening the live database uses SQLite transaction recovery.
Restoring older backups for serving is outside this increment. Before any
such restore can serve, reconcile tombstones and revocations against a
current authority and invalidate earlier evidence IDs. The small-corpus
baseline uses SQLite serialization for short write transactions, in-memory
preparation, and an unranked candidate read. Application runtime bounds,
production identity, backup retention and restore operations belong to later
milestones.

## EKA 1.3 vector index

One SQLite file holds one active vector build. Its metadata contains a
monotonic index generation, the exact corpus generation, and the complete
embedding profile (name, dimension and version). A provider must change the
profile whenever its text mapping changes. The offline adapter uses stable
hashed token counts, with 64 dimensions and an explicit algorithm version.

A build reserves a persisted attempt in a short write transaction and reads
the live, effectively visible chunks in a snapshot. The trusted offline
operator may build across tenants. Batches of at most 64 chunk texts are
embedded outside SQLite transactions. The application verifies batch
cardinality and validates finite numeric components, dimension and nonzero
norm before storing normalized vectors. It reuses vectors only when chunk
identity and the entire profile match the previous build. Changing metadata
that affects the immutable chunk identity requires embedding again.

The final transaction checks the corpus generation and the reserved index
attempt before replacing the vector rows and publishing the build. A failed
or overtaken build leaves the previous build in place. Any effective corpus
change, including a restriction committed before failed body preparation,
makes that build unavailable until rebuilt. Deletion removes the relevant
vectors through the chunk foreign key even when another connection uses
the original corpus interface.

The query provider receives only the bounded question. The SQL candidate
read applies current tenant and group authorization, active version, and
firmware applicability before vectors or excerpts reach the ranker.
Firmware-specific documents require an exact firmware value. A missing
firmware value selects only unrestricted documents. Exact cosine uses the
dot product of normalized vectors, sorts by descending score and ascending
chunk ID, and returns at most 50 hits. This small-corpus baseline reads all
eligible vectors and ranks them in process.

Indexed evidence IDs bind the database namespace, corpus generation, build
generation and chunk ID. Every evidence lookup rechecks eligibility in the
current build and returns the same unavailable result for stale, absent or
unauthorized IDs. Search also checks the build after query embedding and
before return. A concurrent commit can still occur after the final check.
Any later response boundary must recheck referenced evidence under the
current principal. The existing corpus evidence interface remains available
for its unranked use case.

## EKA 1.4 grounded generation

The query service binds a retrieval result to the database namespace,
corpus generation, index generation and embedding profile. It selects up
to eight ranked chunks and at most 6,000 excerpt characters. It re-reads
the selected IDs in one SQLite snapshot under the original principal and
firmware before sending the question, firmware and ID/excerpt pairs to the
adapter. Rankings, ACLs and account identifiers stay in the application.
The adapter has no tools or action interface. Treat question, passages and
returned text as data throughout.

An adapter returns a completed draft with bounded structured claims or a
typed abstention reason. The scripted adapter matches known E42 questions
and fixture passages. Its firmware ambiguity and conflict decisions apply
to these fixtures within the authorized context. A positive cosine score
only contributes to ranking. A claim must cite a complete exact excerpt,
with every cited ID present in that request's context. This deliberately
extractive rule checks citation and quote integrity. It cannot establish
relevance, entailment, coverage or accuracy. An excerpt can itself contain
untrusted instructions. Consumers must render it as text.

Malformed output and provider exceptions produce distinct safe typed errors.
A complete, well-formed draft with a fabricated ID or unsupported excerpt
abstains with `unverified_grounding`. Answers include only cited evidence,
with locators reserved for the future HTTP evidence route, and abstentions
carry empty claims and evidence. Before returning an outcome the service
revalidates the build and all selected evidence in one current snapshot.
Changes between these checks invalidate the draft with `IndexUnavailable`.
A concurrent commit can occur after either check. The response boundary
cannot revoke what was already passed to a provider or delivered. Hosted
data handling, semantic quality measurement, deadlines and quotas remain
separate gates.

## EKA 1.5 offline HTTP and evidence UI

The launcher requires explicit demo or test mode, a SQLite path, a fixed
synthetic account and a runtime token. The bearer is compared against the
runtime token and resolves only to that account. The corpus resolves tenant
and groups. The launcher binds IPv4 loopback with proxy headers and access
logs disabled. HTTP also checks the peer and Host for loopback. FastAPI telemetry is disabled. Use this
launcher directly on the local machine with the synthetic corpus. The UI
keeps the credential in the active page field and fetches evidence again
when a user follows a citation. It writes question results, excerpts and
errors using text nodes. The server sends a same-origin content security
policy and no-store headers.

Operator publication and vector builds run separately. Each HTTP store
connection is opened read-only and closed in the same worker call. Readiness
checks that the active index profile matches the offline embedding and the
store's corpus generation. Liveness checks only that the app responds.
Queries recheck the build and cited evidence under the resolved principal
after serialization. Evidence reads also recheck the build and the exact
authorized record after serialization. Revocation can still commit between
the final SQLite snapshot and response delivery. Later evidence reads
apply the current authorization and build.

Authenticated query parsing stops buffering after 16 KiB. Existing top-k
and context bounds apply. SQLite uses its default busy timeout and concurrent
requests use framework worker scheduling. There is no EKA-specific
concurrency cap, request deadline, quota, or automatic retry in this
increment. The 504 mapping covers a reported timeout at the HTTP service
boundary. It provides no guarantee that a slow call will be cancelled.

## EKA 1.6 offline acceptance

The local runtime admits four concurrent query and evidence requests per
application event loop in the single-worker launcher. Excess requests receive
429 without an advertised retry delay. The 15-second request budget bounds
awaiting query body data and suppresses successful results that reach the
response boundary after expiry, returning 504 when the worker yields. A
blocking SQLite operation or synchronous adapter may run through the deadline
and hold its slot until it returns. This release provides no hard worker
cancellation, socket admission cap, per-principal quota or retry. Readiness
and liveness have separate routes outside the query/evidence concurrency cap.
Uvicorn uses five-second keepalive and graceful shutdown waits for ASGI
requests. These settings do not bound arbitrary synchronous worker shutdown.

The launcher emits local JSON events for request, authorization, retrieval,
generation, validation and outcome. Events correlate via server-generated
request IDs. They carry fixed route and outcome categories, status, timings,
and stage counts including index generation and context size. They omit
questions, excerpts, IDs for principals and evidence, firmware, headers,
provider exception text and credentials. Access logging and FastAPI telemetry
remain disabled. Hosted budgets, adapter timeouts, cancellation, trace export
and retention policy require a later approved integration.

The Docker image keeps the launcher on container loopback. Smoke requests
enter the namespace with Docker exec. The operator build writes SQLite in its
own volume while the corpus bind is read-only. Serving uses a read-only view
of that volume and a read-only root with dropped capabilities. The wheel
staging and pinned multi-platform bases support a native rebuild. See [project state](../PROJECT-STATE.md#eka-16-offline-acceptance) for ARM64
and x64 runtime evidence and the [acceptance guide](OFFLINE-ACCEPTANCE.md)
for reproduction commands.

## EKA 2.1 candidate hosted adapters

**Status.** Proposed hosted architecture. EAEP checkpoint
`2026-12-09-EKA1-R15`, EAEP commit `13d3d1efbf259949237d0a07ffa5ed4c0253bf5b`
and accepted EKA baseline `d7d10b2eab40f804e5e8e1509293970b4c8b25cd`
come from the authorized handoff. The approved work is offline mock execution.

**Decision and alternatives.** Keep SQLite, the current retrieval and
generation contracts, and the offline defaults. Exercise a candidate Gemini
pair behind two injected adapter boundaries. `gemini-embedding-001` uses
768 dimensions with `RETRIEVAL_DOCUMENT` for chunks and `RETRIEVAL_QUERY`
for questions. The profile version binds both task settings. Changes to the
model, dimension, tasks, preprocessing, or observed embedding mapping require
a new profile and a rebuilt and atomically published index. `gemini-3.1-flash-lite`
is the candidate generator. Both IDs and configurations still need verification
against the approved product and API before any live trial. The scripted
adapters provide a free, reproducible baseline. Local semantic models would
keep content local and introduce model artifacts and runtime dependencies.
Keyword or hybrid retrieval is a separate experiment. An SDK and a thin
HTTP client are both possible future transports. Evaluate SDK dependencies,
auth lifecycle, deadline behavior and wire-level fixtures before choosing.

**Trust boundaries.** Start at [Hosted adapters](../src/eka/hosted.py) and
[synthetic egress policy](../src/eka/egress.py). The adapters accept only an
injected in-process test transport. It receives structured records and returns
normalized mock responses. No URL, credential loader, wire serializer or
application configuration enables live execution. Document and query
approvals are independent. Document approval binds the exact text, immutable
chunk identity (including tenant, document and version) and effective
visibility. The Gemini adapter requires these fields from the trusted
operator build and removes the identity and policy before dispatch. The
contextual build profile forces a fresh index after this policy change.
The fixture operator still establishes synthetic provenance independently
of the adapter. The build detects corpus changes before subsequent batches
and at publication. An authorization change after a snapshot can still
race with dispatch. Generation requires an exact trusted fixture
approval for the question, firmware and ordered ID/excerpt pairs from one
scope/build. Approval is cumulative with current application authorization.
`QueryService` re-reads authorization before constructing the request and
again before releasing a response. Tests may build both fictional tenants
as a trusted operator. Any future hosted build needs independently approved
synthetic provenance and exact document inputs. Exclude real user input,
real/redistribution-cleared material, credentials and personal data from
all hosted experiments. Keep tenant, identity, ACL information and source
paths in EKA. Treat questions and excerpt strings as data. Send no tools,
external actions, URLs for fetching, or conversation history. Reject the
whole request on policy failure.

**Exact excerpts and semantic claim support.** Retain the current exact
excerpt check and final authorization fence. Design future semantic support
as a distinct experimental path. Decompose candidate answers into atomic
material claims with citation IDs. Deterministically resolve each citation
to the exact, current, authorized excerpt and applicable firmware and flag
missing, stale, cross-scope and fabricated citations before review. Assess
entailment, contradictions, applicability and omitted qualifiers independently
using the v2 human rubric. A paraphrase without verified support remains
an abstention under the current runtime rule. Any future runtime acceptance
rule requires separate design and approval. Use no model judge in this
increment. See the [v2 protocol](EVALUATION.md#eka-2-evaluation-protocol-v2).

**Proposed hosted operating limits.** For a separately authorized synthetic
pilot, start with one dedicated worker and one in-flight provider call, at
most one query embedding and one generation per question, at most 64 chunks
per build batch, 10 provider calls/minute and 100 total attempts per run.
Cap inputs at 2,048 tokens per embedding item, 8,192 tokens per embedding
request or generation request, and cap generation output at 512 tokens.
Reserve up to 100,000 total tokens per run including generated tokens.
These are proposed ceilings, subject to approved latency, usage and spend
limits, with fixture text and context also bounded locally. Count all
attempts and reserve budget before sending. Include prompts and provider
framing in token measurement. Missing trustworthy token counts, budget or
cost estimates block live calls. Use a five-second total per-call deadline
within the existing 15-second query envelope, a bounded response body and
hard transport cancellation. Zero automatic retries and zero fallback for
the initial pilot. Quota, timeout, provider errors and malformed bodies
fail closed. Disable egress and require operator review on any scope,
canary, injection containment or integrity failure, credential anomaly,
unexpected model/version, missing usage, first quota response, first
timeout or upstream failure, or a budget/rate/spend ceiling. Record only
redacted categorical events and counters. The mock checks output token
count, fixed outcomes and elapsed time once the transport returns. A mock
that ignores its timeout can still block.

**Credential isolation and approval gates.** Give only the future isolated
transport process access to a minimally scoped project-specific runtime
identity from an approved secret mechanism. Prefer workload identity where
supported. Avoid personal credentials, browser keys, default credential
discovery, shared mounts and logs containing headers or raw bodies. Scope
outbound access to the reviewed endpoint. Define rotation, revocation,
operator shutdown, redacted usage reconciliation and incident ownership.
EAEP must approve provider product and region, retention/training terms,
data scope, identity and credential mechanism, egress controls, quota and
spend limits, wire transport and deployment separately before live execution.
Cloud Chat independently reviews the offline change first. Repository
publication, project/credential provisioning and live experiments require
separate authorization.

**Residual risks.** Canary detection covers a narrow set of strings.
Trusted fixture approval is the primary control and needs independently
verified provenance. Arbitrary approvals from caller input would defeat it.
Neither canaries nor exact citations establish semantic safety, and prompt
injection may evade pattern checks. Restrict inputs and keep the transport
without actions. Authorization can change after a snapshot and transport
cannot retract an accepted payload. A future pilot needs a scoped immutable
synthetic fixture set and an approved revocation and incident model.
Mock response shape does not establish real Gemini wire or model behavior.

## EKA 2.2 synthetic Gemini smoke transport

The [smoke procedure](GEMINI-SMOKE.md) records the transport comparison and
the operator-only execution path. Curl provides fixed-host Developer API
requests and gives the synchronous adapter a process it can terminate on
deadline or cancellation. The dedicated evaluator uses a fresh live embedding
profile and one frozen document and question. It caps the run at three
attempts, reserves approved input and output ceilings and verifies reported
generation usage. The operator reconciles reserved embedding usage against
provider-side records. Preparing this path is within the offline engineering
authorization. Provisioning and live dispatch require their separate EAEP
approvals.

## EKA 2.3 campaign-scoped application runtime

FastAPI selects offline or Gemini providers at startup. The hosted path
has a distinct 768-dimensional profile and checks the exact approved
index corpus on readiness. Test indexes share the wire contract with
a separate mock profile. The browser can submit one precisely approved
principal/question/firmware tuple. The evaluator uses its own frozen case
scope. Each generation excerpt must match an index-scoped ID and exact
approved bytes applicable to that principal/version, then pass the shared
current authorization and exact-excerpt service checks. Count and inference
both recheck the active build immediately before dispatch. A change after
that final fence remains possible. Already transmitted evidence cannot be
retracted, and final application revalidation still applies.

The campaign uses the bounded curl wire protocol proven in EKA 2.2. Request
ordering and poison-on-failure for historic smoke runs stay isolated in the
original smoke transport. The campaign has independent count and inference
deadlines, a 60-second hosted HTTP envelope, no retry, a durable pre-dispatch
SQLite ledger, and a local single-campaign lock. Attempts start at least
six seconds apart. Activation verifies the approved ledger identity, owner
and permissions. The operator retains the same ledger and index across
quota windows and protects them from replacement and rollback. The ledger conservatively
retains unknown attempts across process loss. A late upstream success cannot
become a successful HTTP response. Offline HTTP retains its 15-second limits
and the v1 schemas and fixtures. See the [campaign proposal](HOSTED-CAMPAIGN.md).

## EKA 4 R21 recovery direction

EAEP selected [selective LlamaIndex-led recovery](../ARCHITECTURE.md) after the prior custom approach failed to earn owner product acceptance. This supersedes R20’s framework deferral for prospective recovery only. Preserve historical custom baselines, scoring and the failed EKA candidate. Existing security and contract boundaries, application foundations and portable provider interfaces remain. A-01–A-03 are design dispositions. A-04 is verified, EAEP accepted and IEA Cloud satisfied. A-05 custody and A-06 publication remain open in the review baseline. B implementation and hosted inference are suspended. See [EAEP R21](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/blob/98c691ddf2053928693a3790a3571bdfcc2886f7/PROJECT_STATE.md), [focused IEA assessment](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7788757875), [verified freeze](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7789714499), [EAEP decision and sequencing proposal](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7789786116), and [IEA final A-04 disposition and sequencing conditions](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7789826536), and [EAEP owner-approved sequencing amendment](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7789887355).
