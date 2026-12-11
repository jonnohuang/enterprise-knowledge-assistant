# Bounded private customer Gemini demonstration

On December 11, 2026, the owner confirmed that the existing `eka-dev`
credential binding matched the dedicated EKA Gemini Development Paid Tier 1
project. Cloud Chat reviewed the Paid Services and data-use terms effective
March 23, 2026. Limited safety, security and legal logging remains
applicable. The credential and its proxy placeholder stayed private.
[Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms)

The activation binds owner grant `EAEP-2026-12-11-EKA4-PUBLIC-DATA-R1` to
packet SHA-256
`063fbc6c440872a2b2a032f0e861a0fe4ae5f7ec524327a47d34cce70dd524f1`
and ends December 12, 2026, at 2 p.m. Pacific. A separate recomputation
matched the canonical packet and request envelopes, and the 13 local
provenance hashes matched. Gemini received only six reviewed factual
summaries and the four selected exact questions. The reviewed
source packet attributes Wix.com AI Research, NVIDIA and IBM and avoids
verbatim IBM excerpts with unresolved document-specific rights.
[Packet](../src/eka/portfolio_data/hosted-packet.json) · [Provenance](../src/eka/portfolio_data/provenance.json)

## What happened

Chromium ran the live loopback browser on Linux ARM64. The SQLite index
used `gemini-embedding-001` at 768 dimensions and standard dense ranking.
Gemini reported `gemini-3.1-flash-lite` for all four structured generation
responses. The model selected evidence IDs, and EKA returned the verified
passages. The browser showed the configured model and database.

| Scenario | Guided case | Browser outcome | Exact citations reopened |
| --- | --- | --- | ---: |
| Wix Customer Support | Keep DNS with my registrar | Answered both sides of the DNS management comparison | 2 |
| Wix Customer Support | Ask for a guarantee | **False answer.** Propagation and certificate timing did not establish zero downtime | 1 |
| IBM Enterprise Technical Support | Diagnose a failed Atlas index and search | Answered the index lookup and literal hyphen search | 2 |
| IBM Enterprise Technical Support | Investigate a missing DataPower metric | Abstained with `insufficient_evidence` | 0 |

Both paraphrased multi-source questions were relevant and complete in
engineering review. Unsupported-case abstention was **1 of 2**. Citation
integrity was **5 of 5** and does not establish that the Wix citation
answered the question. Arbitrary exact-unapproved wording returned 403,
a foreign role change returned 403, and the unauthenticated v1 query
returned 401. The ledger recorded no extra attempts for these checks.
This bounded run establishes live customer functionality. The Wix false
answer remains an open acceptance issue.
[Sanitized browser evidence](../evaluation/portfolio-live-r1/browser.json)

## Shared ledger

The live run added six document embeddings, four query embeddings and
four generations, all HTTP 200 with zero retries. Provider responses did
not report embedding usage, so all ten embedding holds remain. The
generation settlement includes reported thinking. The reserved output
ceiling remained 65,536 model tokens plus the 512 visible-token cap.

| Application accounting | Before | Added | After |
| --- | ---: | ---: | ---: |
| Paid attempts | 75 | 14 | 89 |
| Reported usage at planning rates | $0.25530 | $0.03485 | $0.29015 |
| Unresolved holds | $1.46462 | $0.05370 | $1.51832 |
| Accounted toward the $5 cap | $1.71992 | $0.08855 | $1.80847 |

Arithmetic headroom was **$3.19153** after the run. The earlier
reservations were carried forward. The owner's prepaid and promotional
balances, and provider-reported spend, are separate billing observations
and may lag. This table does not reconcile charges or release holds.

## Owner browser review

From the updated checkout on the Mac that already has the `eka-dev`
Docker Sandbox and the existing Gemini binding:

```sh
./scripts/start-demo.sh --sandbox-portfolio
```

If the older sandbox demo is running, use
`./scripts/stop-demo.sh --sandbox` first. The launcher uses the same Mac
localhost port 8000, exact sandbox gateway and application session checks.
It requires the prepared customer index and shared ledger. Startup and
readiness make no provider calls. The browser opens at
[Mac localhost](http://127.0.0.1:8000/). The browser in this run was tested
inside the sandbox. The Mac forwarding command remains an owner check.

The existing evidence is sufficient to review all four outcomes. If you
replay a guided question while the grant and budget remain active, it makes
new chargeable attempts. The two multi-source questions and the DataPower
abstention are verified above. Treat the Wix guarantee case as a known
limitation. Stop with `./scripts/stop-demo.sh --sandbox`.
