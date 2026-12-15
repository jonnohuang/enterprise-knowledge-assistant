# EKA 4 offline RAG framework comparison

Retain EKA's Python retrieval and fusion for v1.0. LangChain's tested fusion component produced no customer-visible or maintainability benefit on this set. Defer LlamaIndex runtime evaluation to v1.1 if a lower-dependency integration and a material use case emerge.

EAEP R19 authorized this experiment after containment and checkpoint publication. The existing EKA verification handoff confirmed the corrective checkpoint and executable. This experiment uses the reviewed offline catalog for those profiles and builds the fictional scenarios in a disposable SQLite database. [EAEP R19](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/blob/3362ac8950f4c0a2a588e1c6c89be1dff285c828/PROJECT_STATE.md#r19-operating-model-and-parallel-roadmap) · [EKA checkpoint](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/8f215f696981157bc5c0ba038663d6d72168f683) · [Core RAG revision](../../docs/CORE-RAG-REVISION.md)

## Results

| Measure | EKA Python | LangChain |
| --- | ---: | ---: |
| Evidence groups in the retrieved pool | 29/33 | 29/33 |
| Evidence groups reaching answer context | 15/33 | 15/33 |
| Cases with complete required context | 8/20 | 8/20 |
| Evidence groups present in verified claim text | 14/33 | 14/33 |
| Positive cases with the expected outcome label | 15/20 | 15/20 |
| Unsupported or ambiguous cases handled as expected | 4/4 | 4/4 |
| Wrong-applicability sources or authorization violations observed | 0 | 0 |
| Returned citations reopened under caller authorization | 17/17 | 17/17 |
| Forged citations accepted | 0/1 | 0/1 |
| HTTP v1 query, evidence round trip and denial checks | Pass | Pass |
| Median query time on this host | 92.0 ms | 87.9 ms |
| Median fusion time on queries that reached fusion | 0.036 ms | 0.133 ms |

Each arm ran eight owner regressions, eight unfamiliar collection questions, four unfamiliar fictional scenarios and four negative cases. Source IDs and fixture-specific content cues define the 33 required groups. Context completeness requires all groups for a positive case. An `answered` outcome can still omit a required group. Applicability checks use selected source metadata and explicitly excluded synthetic documents. The runner publishes group matches and ordered-rank hashes, without passages, model drafts or answers. Timing is one warmed sequential pass per arm and cannot establish a stable latency difference. [Frozen cases](cases.json) · [Paired case-level results](results.json)

LangChain changed the fused order in 16 cases. All scored outcomes were identical. In the synthetic alarm case, both required groups reached retrieval and neither reached the context. In the visitor badge case, both steps reached the context and the deterministic draft included only the return step. These failures occur after fusion.

The experiment replaces only reciprocal rank fusion, using actual LangChain `EnsembleRetriever.weighted_reciprocal_rank`. Unchanged EKA code performs authorized SQLite FTS5 retrieval, hashed-token cosine ranking, context selection, deterministic passage selection and citation validation. The comparison measures real local lexical retrieval and deterministic output. Existing hosted recording tests supply separate controlled evidence for the hosted boundary. The experiment did not measure semantic queries, semantic reranking, or natural-language model generation. It did not use stored hosted vectors as question embeddings. [Experiment adapters](fusion.py) · [Existing recording tests](../../tests/test_knowledge_hosted.py)

## Dependency and integration findings

Wheel-only resolution on Linux ARM64 CPython 3.14.10 used exact constraints for overlapping EKA pins. Sizes describe compressed wheels for this platform.

| Package scope | License | Resolved packages | Wheels | Status |
| --- | --- | ---: | ---: | --- |
| `langchain-core==1.9.5` | MIT | 33, including 24 above EKA | 12.8 MB | Metadata screened. Core excludes `EnsembleRetriever`. |
| `langchain-core==1.9.5` plus `langchain-classic==1.1.0` | MIT | 36, including 27 above EKA | 18.5 MB | Hash-pinned install, import, offline runtime and consistency check passed in a disposable environment. |
| `llama-index-core==0.14.26` | MIT | 62, including 51 above EKA | 55.4 MB | Compatible wheel resolution and source review. Native execution blocked by installation scope. |

LangChain adds mandatory LangSmith client code, and the classic package brings SQLAlchemy and text splitters. The runner disables both LangSmith and legacy LangChain tracing switches, invokes the fusion method directly and blocks socket connection, DNS and subprocess audit events. Only opaque chunk IDs and ranks reach the framework. LangChain returns order alone, so the adapter supplies decreasing scores to EKA's existing secondary sort. Replacing EKA's 11-line fusion function would add document conversion, score translation, package maintenance and tracing controls. The embedding and generation interfaces stay with EKA, so this use adds no provider portability. [LangChain Core](https://pypi.org/project/langchain-core/1.9.5/) · [LangChain Classic](https://pypi.org/project/langchain-classic/1.1.0/) · [Installed wheel pins](langchain-linux-aarch64.txt)

LlamaIndex Core includes NumPy, Pillow, NLTK, tiktoken, SQLAlchemy, workflows and instrumentation. The source-reviewed prototype uses `QueryFusionRetriever` with one query, a local mock LLM, no registered callback handlers and opaque node content. It needs explicit model configuration because upstream defaults may resolve a model. Its reciprocal rank calculation uses zero-based positions and deduplicates via node content hash. This setup and offline imports remain unverified. The blocked arm has no case scores or observed safety results. [LlamaIndex Core](https://pypi.org/project/llama-index-core/0.14.26/)

No reviewed and authorized local semantic reranking model was available in the existing EKA assets and model caches checked for this task. A future evaluation can put a local scorer after authorization and before context selection, give it the same scoped pool in every arm, and test required context alongside latency and citation reopen. [Earlier local reranking evaluation](../../docs/SEMANTIC-RETRIEVAL-R1.md)

## Reproduce

Use the locked EKA dev environment and an existing profile root containing both reviewed offline SQLite indexes and their source metadata. The runner verifies catalog input digests and opens the indexes read-only. Set `EKA_CATALOG` to that local directory. The package setup below is separate from the application and is specific to the screened Linux ARM64 wheels.

```sh
eka_framework_env="$(mktemp -d)/framework"
uv venv --python 3.14.10 --no-python-downloads "$eka_framework_env"
uv pip sync --python "$eka_framework_env/bin/python" --only-binary :all: \
  --require-hashes --strict evaluation/framework-p1/langchain-linux-aarch64.txt
uv pip check --python "$eka_framework_env/bin/python"

uv run --locked --offline env \
  PYTHONPATH="src:tests:$eka_framework_env/lib/python3.14/site-packages" \
  python -B evaluation/framework-p1/run.py --catalog "$EKA_CATALOG" \
  --output /tmp/eka-framework-p1-results.json \
  --variant custom --variant langchain --variant llamaindex
```

A baseline-only run uses `PYTHONPATH=src:tests` and `--variant custom`. For metadata screening on this platform, supply the direct pins in the table to `uv pip compile` with `--only-binary :all:`, Python 3.14.10 and a constraints file of registry pins extracted from the application's `uv.lock`. This resolves wheel metadata without installation.

## Verification

The locked sync and dependency consistency checks, Ruff format and lint, 590 application tests and all six existing offline evaluation gates passed. The experiment separately tested foreign rank ID rejection, forged citation rejection, restricted evidence denial, missing authorization and HTTP v1 evidence round trips. Redacted Gitleaks 8.30.1 scans of the staged diff and complete changed files reported zero findings. The existing browser and container artifacts were outside this change. No hosted inference, external corpus processing, remote traces or provider verification was used.
