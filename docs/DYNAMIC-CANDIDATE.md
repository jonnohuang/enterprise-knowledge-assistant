# Evidence Desk dynamic candidate

This records the R18 dynamic-retrieval baseline and its R2 rehearsal. The
[private R2 runtime and acceptance guide](CUSTOMER-LIVE-R2.md) describes the
later browser integration and activation boundary.

## Product behavior

Guided examples and typed questions use the same SQLite retrieval path.
The offline adapter retrieves passages allowed by the caller's tenant and
group, then evaluates material clauses, product identifiers, version and
timing qualifiers, and the requested relationship. It returns extracts
with exact citations when each requirement has support. When support is
incomplete, it abstains. The browser can show authorized related search
results in a separate section. HTTP v1 still returns empty claims and
evidence on abstentions. The hosted R1 path applies the same check to
the model's selected citation set without changing the approved outbound
packet.

The local matcher uses a small support vocabulary and conservatively
tests for coverage. It is not a general entailment engine. It can miss
unfamiliar phrasing, indirect comparisons, ambiguous sources or facts
requiring multiple reasoning steps. Keep the frozen R1 Wix propagation
false answer as a historical result. The new local evaluation includes
fresh paraphrases, incomplete requests and unsupported conditions, and
does not rerun that live benchmark. [Fresh cases](../evaluation/dynamic-r18/cases.json) ·
[Prior live evidence](CUSTOMER-LIVE-ACCEPTANCE.md)

The regenerated Pages artifact is explicitly recorded. It was captured
from the dynamic offline engine. The older v2 fixtures remain available
for comparison. [Recorded demo and publication](PAGES-PREVIEW.md)

## Safety policy and limits

The application screens guided and typed questions before opening the
retrieval/provider path. Input screening normalizes compatibility
characters, checks two layers of URL and HTML-entity encoding and removes
Unicode format characters for inspection. It rejects common contact,
payment and credential patterns, confidentiality markers, instruction
overrides and directed abuse. Ordinary profanity in technical questions
is allowed. Unsafe or uncertain requests get a fixed explanation. The
application records only request ID, route, status and bounded counts.
It has no transcript or agent-memory sink.

Retrieved passages are screened after authorization before entering
generation. Released claims and evidence reads are screened again. The
private R1 provider retains exact egress and does not send arbitrary
questions. The mocked R2 generation envelope carries provider safety
settings as defense in depth. The application gate remains independent
of provider moderation.

A local recognizer was chosen over Microsoft Presidio for this candidate.
Presidio could improve contextual PII recognition but adds dependencies
and a model lifecycle that would invalidate the current small offline
runtime. The local rules miss some names, international formats,
obfuscations and context-dependent confidentiality or abuse. They can
reject legitimate discussion of these subjects. Restrict the corpus and
audience, preserve explicit consent and review false positives before
enabling new egress.

## Controlled R2 proposal

The R2 policy rehearsal accepts a trusted user identity, the versioned
disclosure and consent, a maximum 1,000-character question and current
authorized passages whose exact digests were reviewed. Material scope is
checked locally. An off-topic or incomplete request may abstain before
embedding. The gate checks a fixed embedding and generation destination,
expiry, revocation, single flight, per-user and shared daily attempt
quotas and conservative reservation costs. A generation draft can only
refer to reviewed supplied excerpts. Unsafe, unexpected or incomplete
drafts are withheld. The implementation is a credential-free mock
adapter outside all runtime provider selections.

Approve named identities and an exact expiry before considering live
R2. Use 12 attempts per user and 24 total per Pacific day as initial
limits. Keep the existing **$5 cumulative inference cap**, carrying
forward the **$1.91401** accounted over 105 paid attempts, including
**$1.55599** in unresolved holds. At the read-only check,
reported-use accounting was **$0.35802** and arithmetic headroom was
**$3.08599**. The mock is single-process; a live activation requires
the existing durable, single-flight ledger and revocation lookup across
workers, with no reset or release of existing holds. Confirm the actual
trusted identity source and budget, switch on disclosure for those users,
and repeat zero-dispatch safety checks before enabling the sole approved
Gemini destination. R1's existing grant expires December 12, 2026 at
2 p.m. Pacific. R2 requires separate authorization even within that window.

Infrastructure funding is a separate **$5 monthly notification proposal**.
Billing notifications and Cloud Run scaling are not spend caps.
[Cloud delivery and release steps](GCP-DEPLOYMENT.md)

## Interviewer walkthrough

1. Open the recorded demo and confirm the recorded engine and sources are
   visible.
2. Start the offline demo and ask “Which organization controls DNS with
   Wix pointing versus name servers?” Inspect both cited excerpts.
3. Ask “Do Wix name server changes come with a promise of zero downtime?”
   Check the abstention and related search results. Compare with the
   frozen live Wix failure.
4. Use the Atlas category to request the failed document lookup and
   literal hyphen syntax in your own words. Add an unsupported automatic
   retry requirement to see a partial match withheld.
5. Demonstrate the offline escalation role and loss of citation access.
   Then discuss how the R2 gate, private cloud proxy and digest-based
   release fit into a pilot for a named reviewer.

## Candidate checks and approvals

The fresh packet's three supported paraphrases returned their expected
sources and all five unsupported or incomplete questions abstained.
Linux Chromium verified typed and guided flows, exact citation reads,
related search evidence, role changes and the 390 px layout. The
standalone and project-subpath replay checks passed. The non-root
read-only cloud image passed locally without IAM or provider traffic.
Terraform format, locked provider initialization and schema validation
passed, along with release workflow linting.

Start with owner review of the updated offline and recorded experience.
Then approve Pages publication separately. R2 inference requires a
separate activation review and the durable ledger and identity
integration in the proposal. GCP requires an approved project purpose,
billing and IAM grants, the GitHub environment review gate and a
reviewed plan and digest before bootstrap, proxy smoke, promotion or
teardown. [Desktop capture](images/r18-dynamic-evidence.png) ·
[Mobile capture](images/r18-mobile-abstention.png) ·
[Recorded capture](images/r18-recorded-evidence.png)
