# Enterprise Knowledge Assistant specification

Version 1.0.1 · 2026-12-08

## Customer and outcome

A support engineer diagnosing a fictional network appliance needs the applicable setup procedure or error-code resolution and its source before replying to a customer. Manuals vary by firmware and visibility. The demo walks through an evidenced E42 diagnosis, an unsupported question and a restricted document that an unprivileged engineer cannot discover. The intended result is a faster, auditable support response. Measure quality before claiming time savings.

## MVP and boundaries

- Ingest approximately ten original synthetic Markdown manuals, runbooks and release notes from a scoped operator directory. Find answers in the active documents for each authorized tenant and firmware context.
- Serve a read-only FastAPI query and evidence view. Provide a same-origin HTML/CSS/JS page with a question form, loading and error states, answer or explanation of abstention, and keyboard-accessible evidence links. Render content as text, avoid cross-origin access and browser credential storage.
- Support idempotent updates and deletions, reproducible evaluations, and redacted request telemetry. Demonstrate isolated users and tenants before including an online provider.
- Exclude arbitrary uploads, URLs and connectors, PDF/OCR, end-user administration, ticket writes, agentic retrieval and internet search. Fine-tuning, LoRA/QLoRA, self-hosted GPU inference, vLLM and training infrastructure are optional future work. Application containers, CI/CD and Terraform remain in scope as later gates.

## Boundaries and interfaces

Flow: operator manifest → parser → chunker → EmbeddingProvider → transactional corpus and index. Request: FastAPI identity dependency → query service → Retriever scoped to principal → GenerationProvider → evidence and response validation → API/UI. Auth and evidence policy live in the application. Adapters own provider credentials, timeouts, normalized errors and token usage. Keep runtime dependency wiring at the service edge.

| Interface | Input and output |
| --- | --- |
| EmbeddingProvider.embed | Bounded batch of texts and configured embedding profile → finite vectors plus dimension/model metadata and optional usage. Validate length, dimension and norms. |
| Retriever.search | Query vector, server-resolved tenant and groups, optional firmware, bounded k and active build → ranked authorized evidence with scores. Stable ordering by descending score then chunk ID. Score is internal. |
| GenerationProvider.generate | Bounded question and authorized evidence → typed draft claims keyed to supplied evidence, usage and finish status. Output is untrusted. |
| CorpusStore | Prepare version/build, activate with expected generation, tombstone with expected generation, fetch authorized active evidence. Storage transaction owns publication. |

Start with SQLite and exact cosine over an authorized candidate set of normalized vectors. This small-corpus option gives reproducible rankings, transactional metadata/vector replacement and a single local volume. Benchmark before choosing a dedicated store. Fake adapters support offline contract checks and provide deterministic outputs. After approval choose one hosted embedding/generation pair behind separate adapters. A model/dimension change requires a rebuilt generation and atomic cutover. API compatibility alone does not verify model parity.

## Data and lifecycle

| Entity | Required fields and constraints |
| --- | --- |
| Document | tenant_id, document_id, title, source_label, firmware applicability, visibility (tenant-wide or explicit group allowlist), active_version_id, lifecycle state, timestamps and manifest revision. IDs and ACLs originate in the trusted operator manifest. |
| Version | version_id derived from canonical content and indexed metadata, document ID, content hash, parser/chunker version, build ID and ingestion timestamp. Document ID remains stable across updates and is never reused after tombstoning. |
| Chunk | chunk_id derived from tenant/document/version, chunker version, section path and ordinal; heading path, source line range, normalized text, ordinal, embedding profile and vector. |
| Evidence | opaque evidence_id scoped to the exact indexed chunk and build, document_id, version_id, title, section, line range, retrieved excerpt and relative evidence URL. Publish only authorized fields. |

Reject invalid manifests, path escapes and symlinks, unsupported encoding and oversized documents. Baseline defaults are UTF-8 Markdown, 1 MiB per document, heading-aware chunks up to 1,200 characters with up to 150 characters overlap within the section. Preserve raw line provenance and tune these experimental defaults with the dev split. First validate the entire requested document update. Stage embeddings outside the active transaction, then atomically publish using compare-and-swap on the expected manifest revision. Same revision and content is a no-op. Failed builds keep the previous content only while its access policy remains valid. Apply revocations atomically before any slower reindexing and recheck active state and ACL before generation and response. Delete atomically tombstones and removes active chunks/vectors. Previously issued evidence links return 404. Remove staging leftovers and document backup expiry and restore behavior before retaining real data. Restores must reapply tombstones and revocations before use. MVP permits one writer and bounded readers. During storage implementation, specify document version as the content/provenance revision, policy revision as the visibility decision revision, and index generation as the published retrieval snapshot for a specific embedding build. Define which transitions advance each identifier, whether they change together, how evidence IDs bind exact chunks and published generations, and the stale ID behavior under rebuild, revocation and restore. Cover these semantics with lifecycle tests.

## Grounding and authorization

Resolve principals server-side. Start with synthetic users and groups and a local-only fake identity mechanism that fails startup outside explicit demo/test mode. Browser and service-supplied tenant, groups and headers cannot grant privilege. Enforce default deny before scoring, before evidence goes to the model, and on each evidence read. Recheck ACL and build before publishing an answer and discard responses if relevant policy or evidence changed. Revocation applies to subsequent reads and responses subject to that final check. Before hosted inference, define the authorization decision points, the accepted in-flight revocation window and handling when access changes mid-request. Apply the pre-transmission and pre-response checks, discard affected drafts and document residual races. Evidence already transmitted to a provider or delivered to a caller cannot be recalled. Provider retention and data-handling approval must account for this limitation. Share no response cache in the MVP.

Require evidence for each material claim. Reject unknown citation IDs and validate excerpts against their authorized chunk. Structural validation catches forged references. Citation integrity is a deterministic check on IDs, scope and excerpt provenance. Semantic claim grounding requires separate evaluation for entailment and coverage. Valid citations alone cannot establish semantic correctness. Abstain when active evidence is missing, irrelevant, materially conflicting, or draft grounding cannot be validated. Exclude superseded versions and require explicit firmware match where applicable. If firmware ambiguity affects the answer, abstain with a request to clarify. Operational failures return typed errors. See [contracts](CONTRACTS.md) and [security](SECURITY.md).

## Operations and acceptance

Local target is one non-root container with a separate writable SQLite volume, read-only synthetic corpus, and runtime-injected settings. Use the Python and uv pins in [project state](../PROJECT-STATE.md), a committed verified lock, pinned image bases/digests and installed tool versions once verified in the target sandbox. Validate Linux ARM64 and selected CI/deployment architecture. Bind to the configured port, keep app files read-only where practical and keep credentials out of layers and build arguments. Test persistence, health, startup and SIGTERM. Docker packaging is required for the baseline, even with hosted inference.

Use structured request, authorization, retrieval, generation, validation and outcome spans with redacted metadata. Record counts, top-k, index/model/config versions, latency and error class, usage and cost estimate using dated rate inputs. Record missing usage/rates as unknown. Local events first. Bound request size, context, attempts, concurrency and elapsed time. Collect request-level cost and rolling usage. Configure limits and fail closed for hosted calls without approved budget settings. Distinguish estimated token cost from actual provider bills.

Run locked format, lint, deterministic tests, evaluation and scanner gates in CI. Record run metadata and artifacts. Add image build/smoke checks after the baseline. Review CI pins and use least-privilege permissions. GCP candidate is Cloud Run plus Artifact Registry, workload identity, controlled ingress and scoped secrets. Local SQLite is a demo backend with a volume and is not the durable shared Cloud Run store. Evaluate managed PostgreSQL with vector support or an equivalent authorized store before a persistent deployment. Keep Terraform as separate reviewed plans with budget, region, rollback and teardown gates. Later AWS portability check reuses the image and contracts with AWS identity, registry, runtime and equivalent storage. Neither cloud is provisioned here.

See the [evaluation gates](EVALUATION.md), [roadmap](ROADMAP.md) and [decision record](DECISIONS.md).
