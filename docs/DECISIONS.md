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
