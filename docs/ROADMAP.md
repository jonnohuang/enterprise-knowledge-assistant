# Milestones and gates

| Milestone | Dependency | Completion evidence |
| --- | --- | --- |
| P0.8 Repository setup | EAEP authorization and accepted archive | Verify archive checksum and destination ownership; inspect existing files before selective import; private repo boundaries, ignore checks and approved scanner. EWA gets separate setup when authorized. |
| P0.9 Readiness | P0.8 | Dedicated EKA sandbox with scoped mounts and credentials, sentinel denial, credential/SSH/socket isolation and intended repository access. Verify exact runtime/toolchain, reviewed dependency lock, clean locked installation, scanner operation, credential-free CI bootstrap and authorized Docker build path without widened privileges. |
| EKA 1 Offline vertical slice | Phase 0 closed | Original fixture corpus; deterministic ingest/update/delete and auth; fake providers; v1 API and evidence UI; mandatory application pytest, offline evaluation and actual Docker smoke as their entry points land. An empty suite cannot pass. |
| EKA 2 Hosted vector baseline | Approved provider, budget and data policy | Hosted adapter contract checks; measured held-out gates and failure analysis; demo of cited answer and refusals. |
| EKA 3 Retrieval experiments | Frozen baseline | Expanded held-out benchmark report for keyword/hybrid and reranking. Consider a bounded pgvector or Qdrant comparison only given measured need. Adopt only on evaluation gates. |
| EKA 4 Deployment demonstration | Approved accounts, region, cost/identity and storage plan | Bounded concurrency and load tests with documented limits, Terraform plan review, protected CI/CD, GCP verification, denial, rollback and teardown evidence. AWS portability exercise follows as scoped work. |

See [evaluation](EVALUATION.md) for measured gates. EWA independently implements its workflow after planning and uses the mockable [v1 contract](CONTRACTS.md).

Later portfolio evidence includes simulated customer acceptance scenarios, an engineering benchmark report, a technical demonstration and an operations guide. At a later adapter milestone, run the same contract suite against a second provider adapter to demonstrate portability. Record capability differences and keep hosted calls subject to approval. Permanent Claude-mem is optional and outside offline implementation readiness.
