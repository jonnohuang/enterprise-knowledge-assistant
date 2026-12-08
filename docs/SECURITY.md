# Security requirements

| Threat | Control and verification |
| --- | --- |
| Cross-tenant access, spoofed identity, evidence enumeration | Server-authenticated principals, scoped retrieval before content exposure, per-read authorization, identical unavailable evidence response, no shared cache. Assert provider input and response isolation. |
| Revocation races and stale index | Apply restrictive ACL changes before reindex, generation-aware atomic publication and final authorization checks. Exercise interleaving, failure, delete and restore. |
| Prompt injection and forged output | Treat user questions, corpus and provider responses as untrusted, isolate evidence as data, limit generator privileges to text, enforce output schema and evidence references, escape UI content. Use synthetic hostile instructions to test containment. |
| Operator input/path abuse | Allowlisted Markdown root, manifest validation, size limits and canonical path checks. No URL fetching or unsafe deserialization. |
| Credential or telemetry disclosure | Project-scoped runtime secrets, allowlisted logs without raw content, tokens or headers, scanner on working tree/history, restricted traces and separate approved exports. Use synthetic canaries. |
| Excess load or spend | Size/top-k/token/time/retry limits, concurrency and quotas, usage stop policy and no automatic provider fallback. Exercise timeouts and quota exhaustion. |
| Supply chain and sandbox escape | Review locked transitive packages, pinned images/CI references, scoped mount and process, non-root runtime, no host Docker socket or personal credential stores. Check with synthetic sentinel and mount inventory. |

Synthetic or redistribution-cleared corpus only. Record provenance. Hosted inference requires approval of model/provider, data handling, credential scope, rate and spending controls. Cloud identity and trace export have separate approval gates. Keep app runtime and agent memory separate. Dependency advisory, image and scanner gates apply before deployment. Static package review is limited to files and documented design.
