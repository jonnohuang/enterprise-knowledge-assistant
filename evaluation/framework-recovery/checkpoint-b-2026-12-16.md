# EKA 4 Checkpoint B startup and offline dependency evidence

**Disposition: blocked at offline dependency resolution.** The approved native LlamaIndex runtime could not be installed in `eka-dev` from the available checksum-verified materials. No implementation or dependency lock change was made. The report and wheel-gap inventory are the engineering handoff to EKA Cloud for EAEP Issue #1.

## Verified authority and workspace

- The independently recomputed SHA-256 of the transferred JSON, excluding one optional terminal LF, was `56d6b3e91ec9be10f31fa3b72d872d5321b0b55b2c1cd001b1a7f8d7d0799117`. All 12 decoded payloads matched the manifest UTF-8 byte lengths and SHA-256 digests. Codex read the original assignment, final clearance, route correction and governing excerpts, and verified the explicit owner authorization in the existing execution conversation. EKA Cloud provided source verification through the approved mediated route. [Mediated handoff](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7791226170) · [Assignment](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7790420002) · [IEA clearance](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7790369698) · [Route correction](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7791154662)
- The approved branch started at `65011f23492c5d50aa80b942ae526318b4d0b3aa`, with parent `aae922ac0060244ff0cf39040419e24e2d7f46ce`. Native Git readback matched that recovery head, the preserved candidate at the parent SHA, and `main` at `2b817e431bf058dcfb288fbd56e22745ed0bca27`. Codex verified the exact base in a separate clean recovery worktree. [Recovery base](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/65011f23492c5d50aa80b942ae526318b4d0b3aa)
- The effective sandbox and repository instructions, architecture, state, gates, completion checklist and targeted addendum were checked. All six supplied EKA excerpts matched local Git excerpts at the specified line ranges. Local `sha256sum -c SHA256SUMS` verified all four listed freeze artifacts, and the separately computed overlay digest matched `25d1b50496aea865e2f435c2cc166a2d4f3f94e146c94dd891f0352adff3b804`. [Architecture](../../ARCHITECTURE.md) · [Addendum](../../docs/design/eka4-checkpoint-a-r21-closure/ADDENDUM.md)
- A clean process environment with an isolated HOME and a fresh `unshare --user --map-root-user --net` namespace exposed only loopback and no usable IPv4 or IPv6 route. The resolver and interpreter probes ran in that isolation with an environment allowlist of `PATH` and `HOME` plus shell bookkeeping. No application process was launched. Git transport was exercised separately over the existing EKA publication route.

## Offline dependency preflight

The interpreter identified as CPython **3.14.10** on Linux ARM64, and uv identified as **0.13.13**. The bytes of the local `llama_index_core-0.14.26-py3-none-any.whl` matched its reviewed SHA-256, `6a7189009644ac3fb11c209d3767d35dfb5eea0c874c7a09778ff5c3839694cc`. Its embedded metadata reports MIT, Python `>=3.11,<4.0`, and a direct requirement on `aiohttp>=3.8.6,<4`.

The [published Linux ARM64 wheel inventory](../framework-p2/llama-index-linux-aarch64.txt) has SHA-256 `5c3dd7645e8763c7f5cb172e5b91e7ab79eb7019492ad205c93d3b6d62bbdaed`. Across the available EKA temporary staging areas and provisioned local caches, 12 of 62 published pins had available wheel files matching their hashes. The other 50 exact pins are listed in [offline-wheel-gaps.txt](offline-wheel-gaps.txt), SHA-256 `b3afd8c4ab328fcbea64ce3de9a3bdca981dc178425ba64dead01092dc7714b7`. The list measures verified wheel bytes found in the scanned locations. The explicitly checked `dirtyjson`, `nltk`, `tiktoken` and `aiohappyeyeballs` dependencies also had no named artifacts in the inspected EKA cache or staging paths.

| Probe | Result |
| --- | --- |
| `uv --no-config --no-cache --offline pip install --dry-run --no-index --only-binary :all: --require-hashes -r <published-inventory>` | Exit 1, missing `aiohappyeyeballs==2.7.1` from the verified wheel set. Its expected SHA-256 is `9243213661e29250eb41368e5daa826fc017156c3b8a11440826b2e3ed376472`. |
| Same isolated uv probe with `-c <published-inventory> llama-index-core==0.14.26` in place of `--require-hashes -r` | Exit 1, missing `aiohttp==3.14.5`, proving the blocker on the scoped Core dependency path. Its expected SHA-256 is `1eb8167961ec4dfcc8cb9dd50bd0ee72519f7ef496be95203e49e27b01618382`. |

Both probes passed an explicit CPython binary, a disposable `--target` and `--find-links` pointing to a directory populated only with the 12 independently verified wheel files. The target contained only uv's `.lock` after the probes. Package installation, dependency-lock comparison and a fresh advisory review of a candidate lock remain pending. The next prerequisite is a staged, approved offline wheel set or checksum-verifiable cache that resolves the scoped Core and application lock on the pinned native platform.

## Engineering and assurance status

| Gate or evidence | Result |
| --- | --- |
| Genuine LlamaIndex L2–L4 and A-01 identity/fusion with policy-only postprocessing | Pending. Native import, initialization, stage traces, and negative legacy invocation require the resolved framework. |
| A-02 actual framework prompt/provider-wire round trip, overflow and citation validation | Pending. No frame or provider-wire trace exists. |
| A-03 consent, synchronized admission/revocation, expiry/deadline, quota and ledger settlement | Pending. No recovery runtime or disposable ledger was started. Historical provider ledgers were untouched. |
| Normal CLI, authenticated browser query/citation, compatible bearer v1 query/evidence and independent EWA contract | Pending. No recovery endpoint was started or exercised. |
| Runtime lock, Ruff, pytest, six deterministic evaluation gates, browser/static replay, offline container and CI | Pending for a recovery implementation. This report records the startup and resolver checks only. |
| Evidence publication scan | The evidence diff is scoped to the state entry, this report and the hash-pinned gap list. Gitleaks 8.30.1 scanned the three proposed files with full redaction and reported zero leaks. |
| Semantic acceptance, owner product acceptance and independent B assurance | Pending. IEA clearance in the handoff applies to Checkpoint A. |

Counters for this assignment through preflight are **0 recovery queries, 0 recorded embeddings, 0 recorded generations, 0 reservations, 0 retries, and 0 external inference calls**. The ceilings remain 48 queries and 96 combined recorded calls, at most one embedding and one generation per eligible request. No provider spending occurred. The four-hour timebox carries forward. At 17:14 PST on December 16 the wall-clock interval since the assignment's recorded update was 48 minutes, including transfer and paused intervals. Counting that entire interval conservatively leaves at least 191 minutes at that snapshot. Exact active minutes for earlier stopped turns were unavailable.
