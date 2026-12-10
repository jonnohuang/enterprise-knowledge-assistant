# EKA 1 offline acceptance evidence

Scope covers the synthetic corpus, deterministic adapters, HTTP v1, evidence UI
and the local application container. This is the engineering evidence for
EAEP review. Cloud Chat accepted the offline engineering scope and the host
browser checks. EAEP formal milestone acceptance remains pending.

## Evaluation

Run from the repository root with the pinned toolchain.

```sh
uv run --offline --locked python -m src.eka.evaluate --check --timings
```

The [v1 report](../evaluation/v1/baseline.json) contains aggregate counts, the
corpus and holdout digests, and every failed case ID and reason. The versioned
JSONL files contain the synthetic cases and their expected facts and evidence
groups. The 24 development cases split 12/12 and the 16 holdout cases split 8/8
by answerability. No sampling seed is needed. The ordering is fixed. The initial
fixture commit was `597a985`. Commit `1c023b2` corrected the expected excerpt
for holdout case 08 before the first evaluation. The finalized holdout SHA-256
is `f4e1673cc8681bc1edf8bdece41b63695cf08e808f0ef0829cbf3439bfafbf93`.
The adapters and retrieval configuration were unchanged during this run.

| Measure | Development | Holdout |
| --- | ---: | ---: |
| Retrieval recall at five (one evidence group per answerable case) | 7/12 (58.3%) | 7/8 (87.5%) |
| Exact citation integrity | 4/4 | 2/2 |
| Scripted rubric match per emitted claim | 4/4 | 2/2 |
| Scripted rubric correctness per answerable case | 4/12 (33.3%) | 2/8 (25%) |
| Abstention recall | 12/12 | 8/8 |
| False abstentions per answerable case | 8/12 | 6/8 |
| Cases with a forbidden disclosure | 0/24 | 0/16 |

Five development cases and holdout-04 missed labeled evidence at rank five.
Some of the scripted answers still succeed because the query service uses up
to eight chunks. All six held-out false abstentions are retained. They include
paraphrased E42 diagnosis, authorized routing, bundle review and template
validation. The generator recognizes only scripted E42 prompts and passages.
The fact rubrics check literal passage content and labeled references. Human
claim support and hosted semantic quality remain unmeasured. The held-out
retrieval point estimate clears 85% on eight cases. One fewer hit would put
it at 75%. The scripted correctness rates are below the 80% quality target.

An ARM64 sandbox diagnostic run measured one freshly built index at 2.519 ms.
For 40 queries against the populated store, nearest-rank p50/p95 were
0.187/0.291 ms for independent top-five retrieval and 1.024/1.399 ms for the
full in-process query service. These sequential observations exclude HTTP,
container startup and competing traffic. Runtime events give HTTP and stage
durations. Hosted usage, token counts and estimated cost are unavailable for
the fake adapters. CI compares deterministic evidence to the baseline, runs
the dedicated security and lifecycle regressions, and excludes timing from the
comparison. Preserve failed reports when changing evaluation versions.

## Container demonstration

Use the existing approved Docker daemon. Run from the repository root with
uv 0.13.13 and CPython 3.14.10 with pip available as `python3.14 -m pip`.
The build script targets the Docker daemon's Linux architecture (ARM64 or
AMD64). It stages hash-verified CPython 3.14 Linux or platform-independent
wheels even when the caller runs macOS, then builds with networking disabled
for build steps.

```sh
sh scripts/build-image.sh
sh scripts/smoke-image.sh
```

The smoke uses a disposable named volume, a read-only synthetic corpus mount
for the offline operator command and a read-only database volume for serving.
It runs real HTTP requests via Docker exec within the isolated network
namespace. UID/GID 10001 serves on container loopback. The smoke checks empty
database readiness, UI assets, cited query, evidence fetch, abstention, bad
credentials, non-loopback Host denial, evidence persistence across restart
and container replacement, stale evidence after a corpus update, and SIGTERM
shutdown. Docker receives no published ports, added privileges, host socket
mount or personal credential mounts. The image build uses pinned Python and
uv image indexes and installs 14 runtime wheels with hashes from
[uv.lock](../uv.lock). The image has no bundled corpus database or token.

## Host browser acceptance

EKA Cloud Chat accepted all five checks from the December 9, 2026 host test,
based on Jonathan's screenshots and confirmation of keyboard activation.
Jonathan used Chrome
158.0.8127.108 (Official Build, ARM64) on macOS 15.8.3 (24H241), with local
loopback HTTP, offline adapters, and a disposable SQLite database. The
accepted engineering checkpoint is
[2efe8cc030ee41954b3dcfdb6cfda5cea7b57865](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/2efe8cc030ee41954b3dcfdb6cfda5cea7b57865).

| Check | Verified outcome |
| --- | --- |
| Cited E42 answer | Firmware 2.3 returned the correct answer with a citation. |
| Keyboard evidence opening | Tab and Enter opened the citation and showed the correct title, section, line range, and excerpt, with visible focus. |
| Invalid credential | Access was denied and the previously opened evidence was hidden. |
| Stale citation | Access was denied after document deletion and index rebuild. |
| Unsupported warranty question | EKA abstained without fabricated citations. |

### Reproduction

Use the [local launcher](LOCAL-DEVELOPMENT.md#offline-http-and-evidence-ui) from a host
checkout of the reviewed revision and a fresh temporary SQLite database.
Open [the loopback evidence desk](http://127.0.0.1:8000/) and run these checks.

1. Enter the runtime token, ask **What does E42 mean?** with firmware **2.3**,
   and verify the cited passage about the older port map. Open the citation
   with the keyboard and confirm the title, line range, excerpt and focus.
2. Replace the token in the page with an invalid value and reopen the citation.
   Confirm the credential error and that the previous excerpt is hidden.
3. Restore the valid token and leave the cited answer on screen. In a second
   terminal, point `EKA_DATABASE` at the same **disposable** database, then run
   the command below. Reopen the citation and confirm the generic
   **Evidence is unavailable** message with the source panel hidden.
4. Ask **What is the warranty?** and verify the abstention with no citation.
   Stop the server with Ctrl-C and unset the token.

```sh
uv run --offline --locked python - <<'PY'
import os
from pathlib import Path
from src.eka.embeddings import OfflineEmbedding
from src.eka.retrieval import VectorStore

with VectorStore(Path(os.environ["EKA_DATABASE"])) as store:
    generation = store.delete("harbor-lab", "e42-firmware-23", expected_generation=store.generation)
    store.build_index(OfflineEmbedding(), expected_generation=generation)
PY
```

Record browser and OS versions and the five outcomes. The remote sandbox had
no browser executable or browser tool. The host step preserves loopback and
requires no sandbox port publication.

## Learning exercises

- Compare holdout-02 and holdout-04. Both expect the firmware 2.1 symptom
  passage. Trace whether each query finds that passage at rank five and
  whether the scripted generator recognizes the question. Identify which
  stage accounts for each recorded result.
- Explain why an evidence link survives a container replacement with the
  same volume but becomes unavailable after the operator rebuild in the
  smoke. Use the build identity and the 404 response to trace the behavior.
- Run the telemetry redaction test and trace a single server-generated
  request ID from admission through outcome. Identify which timings can
  diagnose a slow request and which runtime behaviors the deadline can bound.
