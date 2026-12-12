# EKA v1.0 corrective candidate

The implementation follows corrective direction `2026-12-12-EKA4-R18` supplied in the implementation brief. Local acquisition and implementation were authorized. Publication of that revision to EAEP main remains independently unverified. The starting point was proposal commit `cb7b924a01fe02d88c241dec414e385609fb0dd8`, with accepted main at `2b817e431bf058dcfb288fbd56e22745ed0bca27`. The [December 12 failed owner acceptance](CUSTOMER-LIVE-SCALE.md#owner-acceptance-result) and its spend closeout are the historical acceptance record.

## Run the two scenarios locally

Use the repository's [locked Python and uv setup](../QUALITY-GATES.md#toolchain-setup). Fetch the single pinned public GitLab commit into a local Git directory. The profile builder reads pinned blobs from that directory and validates the resulting release against the committed corpus lock.

```sh
mkdir -p var/gitlab-handbook
git -C var/gitlab-handbook init
git -C var/gitlab-handbook fetch --depth=1 https://gitlab.com/gitlab-com/content-sites/handbook.git b14f73c44aabb89ca74fc038da39e45374da2914
uv run --locked python -m src.eka.knowledge_profiles var/gitlab-handbook var/corrective
uv run --locked python -m src.eka.demo serve --knowledge-profiles var/corrective
```

Open <http://127.0.0.1:8000/>. The primary profile is **Employee Knowledge Assistant**. Switch to **Wix Customer Support** to search its separate source set. Type an ordinary question or edit a guided example. Open a citation to inspect the source and expand **Answer details** to see the local execution record. Set a process-local `EKA_DEMO_TOKEN` of 32–256 allowed characters if you need to exercise the bearer-authenticated HTTP v1 routes. The browser uses a separate local session.

The local runtime uses hashed-token vectors, FTS5 and deterministic excerpts. It can expose a relevant condition or process step and abstain or ask a qualifier. The same engine supports a privately authorized Gemini path. Recorded transports exercise that path and the claim-level exact quote checks. The active local browser reports **Offline knowledge assistant**. Test-injected recordings report **Simulated knowledge assistant**. Neither execution bills a provider or establishes Gemini answer quality.

Run the corrective browser check against a built local release using `EKA_BROWSER_MODE=corrective EKA_BROWSER_KNOWLEDGE="$PWD/var/corrective" EKA_CHROME=/path/to/chromium uv run --locked node scripts/hosted-browser.mjs`. Node 20 requires `NODE_OPTIONS=--experimental-websocket`. The browser check exercises the scenario switch, a citation reopening, answer details, clarification, abstention and narrow-screen layout.

## Corpus and provenance

| Profile | Local revision | Documents | Passages |
| --- | --- | ---: | ---: |
| GitLab public handbook | `employee-knowledge-3fd64464760ac3a0a759` | 208 | 3,677 |
| Wix Customer Support | `wix-support-62899e464dd1db90477e` | 258 | 470 |

The [corpus lock](../data/corrective/profiles.lock.json) records each selected document, pinned revision, content hash, chunk identity, source line range and passage hash. The SHA-256 of that file is `3991647704d91384263483d9095369a2beb46d1f88cfd057df2807c16eb9437b`. GitLab rows also bind the original blob hash. The [GitLab selection list](../data/corrective/gitlab-selection.tsv) is the acquisition review queue. The corpus lock is the post-filter selection. The local `sources.json` adds the pinned source URL, attribution, rights, modification notice, employer, available policy date mentions and applicability.

The GitLab selection includes company and product (25), people and time off (21), compensation and benefits (11), expenses and travel (5), remote work (30), onboarding and offboarding (12), IT and equipment (39), procurement (14), security (20) and professional development (31). The largest policies contain multiple sections. Ingestion retains existing section headings and source line positions and prefers paragraph boundaries for the handbook. Screening removes contact identifiers, selected foreign and obsolete sections, code, embedded material, and recognizable external quotations. Public guidance can still have local statutory, worker-type or plan conditions. Dates are source mentions where identified. The snapshot provides no independent validation that a policy remains current. Consult the pinned policy and the People team before relying on it for a personal decision.

EKA is an unofficial demonstration. The GitLab repository's general MIT notice is preserved with the local snapshot. The handbook identifies its own CC BY-SA 4.0 license. Credit GitLab and handbook contributors with the pinned URL and preserve the modification notice and ShareAlike terms when sharing a covered adaptation. The candidate branch carries the selection and checksums. The local output directory contains the prepared GitLab Markdown and vectors. [Handbook usage notice](https://gitlab.com/gitlab-com/content-sites/handbook/-/blob/b14f73c44aabb89ca74fc038da39e45374da2914/content/handbook/about/handbook-usage.md) · [Repository MIT notice](https://gitlab.com/gitlab-com/content-sites/handbook/-/blob/b14f73c44aabb89ca74fc038da39e45374da2914/LICENSE) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)

Wix includes all 250 reviewed MIT-licensed help-center articles attributed to Wix.com AI Research. Six polished source excerpts and two factual summaries fill introduction, feature discovery and shopper shipping gaps. The existing 462 passage inputs matched the previous live index by chunk identity, exact text and visibility. The read-only cache audit found 459 corresponding Gemini Embedding 1 vectors in the resumable cache file. The integration checks the cache vectors against the verified prior index and recovers the remaining three from that index. Eight new inputs need indexing. The old index and cache remain available. The offline browser uses a separate embedding profile. [New Wix source records](../data/corrective/wix/sources.json) · [WixQA snapshot](https://huggingface.co/datasets/Wix/WixQA/tree/d662dc42479c14e202eccd832f8c4b66a035c4cc)

To remove GitLab content, stop the local listener and remove the generated employee profile and any local copies you made, including outputs of the builder, the source checkout and application snapshots. Restart with an independently reviewed replacement release and matching corpus lock. The old evidence IDs are namespaced to their SQLite index and resolve only against that current authorized index. The Wix profile is structurally independent and can be retained in a replacement release.

## Code-reading guide

1. [Source preparation and profile verification](../src/eka/knowledge_profiles.py) pins the source and builds each index. [Ingestion](../src/eka/ingest.py) preserves heading and line provenance.
2. [FastAPI](../src/eka/api.py) reuses the existing loopback, cookie, bearer, body and safety boundaries. Browser profile selection narrows the server-chosen corpus. Corrective HTTP v1 uses the employee profile and its existing response envelope. Historical runtimes keep their original v1 bindings.
3. [Retrieval](../src/eka/retrieval.py) filters via tenant, groups, firmware and profile metadata before hybrid ranking. [The shared knowledge engine](../src/eka/knowledge.py) applies phrase and title signals, selects intact passages within a bounded wire budget, expands adjacent evidence in complex questions, and picks a route after retrieval. System-of-record requests can exit locally.
4. [Synthesis and evidence checks](../src/eka/knowledge.py) require offered IDs and exact supporting spans, reject unsafe drafts, and revalidate the authorized context before returning claims. Citation reopening checks the current index and permissions again. Integrity checks establish provenance. Claim entailment, treatment of exceptions and competing evidence still require semantic review.
5. [Hosted runtime](../src/eka/knowledge_hosted.py) binds a private browser or indexing phase to an approved project, exact corpus and current grant. It reuses [the Gemini transport](../src/eka/development.py), [spending ledger](../src/eka/development_spend.py), [quota policy](../src/eka/development_quota.py) and the resumable vector cache. [Browser code](../src/eka/ui/ui.js) labels each profile’s actual execution mode and displays provider metadata and ledger estimates when available.

IBM Atlas, IBM MQ and Open Liberty stay in historical releases and regression evidence. The historical static replay remains labeled as a recorded demonstration. The corrective browser offers only Employee Knowledge and Wix. Docker and the HTTP v1 fixtures continue to cover the historical entry points. The corrective builder and listener are run from the repository with local profile data.

See the [hosted activation proposal](CORRECTIVE-HOSTED-ACTIVATION.md) for the rights, compatibility, quota and spending boundaries.

## Offline checkpoint verification

- The pinned release rebuilt from GitLab Git objects and reviewed Wix files. The output matched both exact corpus and chunk locks. The previous Wix index and cache were inspected read-only. [Corpus lock](../data/corrective/profiles.lock.json)
- The locked suite passed 555 tests, including profile isolation, citation rereads after access changes, structured synthesis with exact support, recorded routing, conflict abstention, HTTP v1 compatibility and existing spend enforcement. The v1, v2, hosted mock, sparse retrieval, semantic retrieval development and grounding evaluations passed. [Quality gates](../QUALITY-GATES.md) · [Corrective regression tests](../tests/test_knowledge.py)
- Chromium exercised Employee Knowledge first, edited questions, citation reopening, expandable answer details, switching to Wix, shopper shipping, a meaningful clarification, an unsupported request and layout at 390 pixels. The reviewed scale browser and standalone historical replay also passed. [Corrective browser flow](../scripts/hosted-browser.mjs)
- The small offline function check met its declared outcome and content cues on 23 of 28 questions. Citation reopening passed for returned evidence. Five deterministic excerpts missed a material cue for a broad vacation policy, booking a work flight, an onboarding buddy, returning a laptop and downloadable products. These cases remain visible in the evidence and are priorities for separately authorized semantic verification. The check uses evidence reopen and simple content cues. Semantic accuracy across the product remains unverified. [Per-question evidence](../evaluation/corrective/offline-functional.json)



## Prepare local hosted indexes

Use the built offline profile root from the local quick start. The stage command
creates a fresh local SQLite corpus, resumable vector cache and exact outbound
manifest for each profile. It takes no credentials.

```sh
uv run --locked python -m src.eka.knowledge_hosted prepare \
  var/corrective employee-knowledge var/corrective-hosted/employee-knowledge

uv run --locked python -m src.eka.knowledge_hosted prepare \
  var/corrective wix-support var/corrective-hosted/wix-support \
  --previous-index "${EKA_PRIOR_WIX_INDEX}" --previous-cache "${EKA_PRIOR_WIX_CACHE}"
```

Set the Wix paths to the verified prior Scale `live.db` and matching
`.scale-embeddings-*.sqlite3` cache. The staged Wix cache has 462 compatible
vectors after recovery. The source archives and the historical ledger are
opened read-only.

For a later authorized phase, the runtime expects a separately published
`CorrectiveGrant` and a matching unrevoked approval in the existing grant
ledger. The paid phase also checks the matching spend approval. The binding
includes the candidate, selected tier, corpus, request schema, approved
versions and thinking settings, quota evidence, and phase envelope. Free
uses the explicitly approved independent quota ledger, with the same grant
and phase-attempt schema. At the current checkpoint, the hosted commands
fail before loading credentials. The [activation proposal](CORRECTIVE-HOSTED-ACTIVATION.md)
contains the intended operations, indexing counts and reservation options.

## Disposition of the five incomplete answers

| Workflow | Root cause | Synthesis context verified |
| --- | --- | --- |
| Vacation policy | A section introduction consumed the routine context ahead of its substantive child. Context selection now prefers the child when the parent serves as a signpost. | Flexible PTO overview with coordination and coverage requirements |
| Booking work flights | Specialized delegation and exception passages ranked ahead of the general booking rule. Ranking now discounts narrower rules when the question omits their qualifiers. | General Airfare section with the Navan booking requirement |
| Onboarding buddies | Deterministic paragraph choice. Buddy responsibilities already reached generation. | Onboarding Buddies |
| Laptop returns | Deterministic paragraph choice. Returns and offboarding evidence already reached generation. | Laptop Returns and Offboarding FAQ |
| Downloadable Wix products | Deterministic paragraph choice. Product capability already reached generation. | Wix product families and features |

The targeted probes confirmed sufficient passages and bound a recorded
synthesis to exact supporting spans for all five cases. The deterministic
paragraph generator was preserved. Actual Gemini summarization and
relevance require separately authorized live verification. [Context results](../evaluation/corrective/hosted-context-verification.json)

The hosted regression tests exercise both Gemini model request shapes,
quote verification, profile and tier isolation, privacy and consent,
revocation and expiry, provider failures, missing usage, budget ceilings
and protected owner capacity through the actual transport and private
HTTP paths, with simulated wire responses. [Hosted regression tests](../tests/test_knowledge_hosted.py)

The integration checkout passed 568 locked tests and six deterministic
regression commands. Chromium passed the corrective offline, simulated private
corrective, reviewed-scale, R3 and standalone replay flows. The simulated
private flow covered sign-in, different execution modes per profile, consent,
provider diagnostics and citation reopening.
