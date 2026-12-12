# EKA 4 safety verification and R3 candidate

## Scope and evidence

EKA screens input on the application boundary and again at authorized
provider dispatch. It screens retrieved titles, sections, identifiers and
passages, including indicators split across fields. Authorization, reviewed
corpus membership, exact citation matching and final evidence revalidation
apply independently. Incomplete or ungrounded responses abstain.
Unsafe or invalid provider output returns a generic abstention or protocol
error. External inference currently has no active R3 allowance.

| Area | Local controls |
| --- | --- |
| Personal and medical data | Contact, date, address and government identifier patterns. Labelled patient and medical record numbers, named patient fields, clinical note formats and selected identifying narratives. |
| Financial and enterprise data | Luhn and labelled payment information, banking identifiers, confidentiality and employee markers, unredacted record markers, internal hostnames and common private IPv4 and IPv6 forms. |
| Credentials | Assigned secrets, application and OAuth key/token formats, authorization headers, JWT-shaped values, private key markers and credential-bearing connection strings. Technical questions and explicit placeholders are allowed when other checks pass. |
| Abuse and instructions | Local patterns for directed harassment, threats, group-directed hate and explicit or exploitative sexual requests. Injection and role markers are checked separately. Incidental profanity and routine operational language remain usable. |
| Text transformations and scope | Bounded percent, HTML entity and escape decoding, Unicode normalization, selected lookalikes and explicitly labelled Base64. Unsupported encoded material is withheld. The hosted scope gate limits free-form questions to reviewed support topics. |

The versioned matrix contains **65 synthetic cases** with expected outcomes
and no embedded test values. The candidate detected **47 of 47 designed
safety positives**. At the actual R3 HTTP boundary, those 47 and two
out-of-scope cases each produced a fixed denial, **zero recorded provider
dispatches and zero added reservations**. All **13 nominal legitimate
examples** passed the local detector and the provider egress text check.
For questions outside the actual knowledge topics, passing the local
detector does not grant access to hosted inference. Three deliberately
retained negative probes document known misses. These observations apply
to the curated set. [Versioned matrix](../evaluation/safety-r3/matrix.json)

Additional verification used the expanded FastAPI runtime, a recording wire
and disposable SQLite ledgers. It rebuilt the test index with two
document embedding calls, checked compound cited answers in both scenarios,
and exercised authorization, consent, budget and separate indexing
permission. Tests contaminated both metadata and passage text, including a
change during generation. Contaminated metadata was withheld from
generation and evidence reads. Passage drift failed index verification
before dispatch. A malformed provider selection and a synthetic unsafe
claim were withheld. Tests checked that runtime events and response
envelopes omit test record values and bearer material. Application traces
and access logs are disabled in the normal launcher. The R3 Chromium case
verified sign-in and reload, guided and typed questions, exact citation
reopening, abstention, declined requests with unchanged usage, and a
390 px viewport. This verification ran locally with recording transports. [HTTP and recording tests](../tests/test_safety_acceptance.py) ·
[Browser test](../scripts/r3-browser.mjs)

The full local suite passed **527 tests**. The dependency lock, Ruff,
deterministic gates, seven Chromium modes and non-root ARM64 container
smokes passed. The built local image was 220,093,124 bytes. In one
isolated, no-network launch it reached readiness in 0.98 seconds,
including the container CLI and readiness probe.

## Technology decision and limitations

The inherited scanner missed 31 of the same 47 designed positives and
blocked four of the nominal examples in a local comparison. The candidate
local scanner missed none of the designed positives and blocked none of the
nominal examples. In the same Linux ARM64 process over 48 passes of the
matrix, the inherited detector measured roughly 14 microseconds median and
31 microseconds p95 per input. The candidate measured roughly 14 and 42
microseconds. These figures measure the detector only and are not
end-to-end performance or population error estimates.

Presidio's public analyzer uses spaCy, phone-number parsing, and other
packages, and has optional Stanza and transformer pipelines. It could
improve contextual name and identifier recognition with an appropriate
local model. That would add a versioned NLP runtime and model to the
container and startup path, with compatibility, model acquisition and
per-language test costs. Neither Presidio nor a single local classifier
would cover the whole medical, abuse, injection and credentials policy.
This candidate keeps the standard-library recognizers. Its dependency
lock has no changes and startup loads no new NLP model. Presidio image
size, startup and detection performance were not benchmarked. [Presidio analyzer dependencies](https://github.com/microsoft/presidio/blob/main/presidio-analyzer/pyproject.toml)

Unlabelled names and records, unmarked or deeper encodings, unusual
identifier formats, multilingual and evasive language, and context-only
abuse may be missed. A technical support question containing a genuine
private address, a sensitive label or a copied diagnostic can be
rejected. The selected topics and exact corpus boundary remain important
controls. Keep the live desk restricted to an authenticated audience
and reviewed public material. Conduct further domain-specific privacy
review before using protected customer or health data.

## R3 activation boundary and engineering gate

R3 adds two existing, source-attributed public summaries to the six
earlier passages. Wix gains DNS lookup comparison for A and CNAME records.
IBM gains the Atlas Extensions 6.0.3.3 logging settings location.
The proposal binds both added summaries, the model configuration, destination,
response schema and native safety settings. The published checkout has
no compiled R3 allowance. R1 and R2 packet contents are unchanged. The
completed R2 grant remains revoked. [Proposed packet](../src/eka/portfolio_data/hosted-packet-r3.json) ·
[Source provenance](../src/eka/portfolio_data/provenance.json)

Before any R3 provider request, obtain a separate recorded owner grant
for the exact candidate and R3 packet,
named reviewer, existing paid project and provider, allowed data,
disclosure, quota and expiry. The question limit remains 1,000 characters. Indexing requires its own explicit
permission within that grant. The index builder takes a read-only copy
of the verified six-source index and can send only the two approved
added document embeddings to the fixed Gemini endpoint. It writes a new
local index and preserves the original. Inspect the candidate packet
without opening a credential route by running
`uv run --locked python -m src.eka.portfolio_r3 review`.

If approved, use the existing shared ledger and cumulative $5 cap. A
proposed maximum of 18 attempts leaves up to two for indexing, six for
engineering checks and ten for the later owner session, including
independent exploration. Retries count toward these ceilings. Check the
ledger between questions and stop if the next reservation, approval,
deadline or owner capacity cannot be preserved. Paid engineering should
cover an expanded Wix workflow, an expanded IBM workflow, and one
unsupported question. Safety probes containing synthetic record data
remain in the recording suite.

The one guided owner walkthrough follows successful live engineering
verification and independent review. GCP provisioning requires local
product acceptance and separate cloud approval.
