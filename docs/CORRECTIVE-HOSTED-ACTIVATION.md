# Corrective private Gemini activation proposal

The combined live engineering assignment is closed and owner acceptance is
pending. Its GitLab activation, Wix corrections, review results and protected
owner capacity are in the [combined handoff](CORRECTIVE-COMBINED-LIVE-R1.md).
The [Wix R1 handoff](CORRECTIVE-WIX-LIVE-R1.md) retains the prior live results and
ledger checkpoint. The proposal below records the original pre-activation
assumptions and links the applicable tariffs and safety settings.

The hosted integration is implemented and verified with recording transports. The published candidate ships with an unset corrective allowance. Executing a real request requires a separately published, phase-specific grant and its matching ledger authorization. Cloud Chat accepted `ca1b72268a48e7356c53d93055298378fb4de9ae` as the offline engineering checkpoint. Live engineering and owner acceptance are pending.

**Executable integration commit:** `3b9fce1cf2020af5fe5ea780c3b4f0fff9292d61`. The branch tip may add handoff documentation. Bind the published executable tree, exact packet, project tier and phase to the activation decision.

The previous grant `EAEP-2026-12-12-EKA4-SCALE-R1` remains revoked. Historical accounting under the $10 planning ceiling is **$2.2183692 accounted**, including **$1.7761162 unresolved**, with **$7.7816308 arithmetic headroom**. The previous $5.90 proposal established no funding authority. The live ledger remains authoritative for outstanding holds and available capacity. [Historical closeout](CUSTOMER-LIVE-SCALE.md#owner-acceptance-result)

## Exact corpus and operations

The [corpus lock](../data/corrective/profiles.lock.json) has SHA-256 `3991647704d91384263483d9095369a2beb46d1f88cfd057df2807c16eb9437b`. It binds each document and passage, including provenance, text hashes and local revision. The locally generated outbound manifests add the exact missing chunk IDs and each encoded input reservation. Both manifests have an empty provider approval.

| Profile | Corpus | Embedding inventory | SHA-256 of local outbound manifest |
| --- | --- | --- | --- |
| Employee Knowledge Assistant | GitLab `employee-knowledge-3fd64464760ac3a0a759`, 208 documents and 3,677 chunks | 3,677 missing, 3,497,881 input reservation tokens in total, 1,669 maximum per chunk | `8e1912eafe72f84909080aa15ae7b1e1fe42005b2a54bb5190a6f7fe1c9ecd30` |
| Wix Customer Support | Wix `wix-support-62899e464dd1db90477e`, 250 retained articles and eight additions | 459 matched the resumable cache and prior index. Three recovered from that verified index. Eight missing, 6,453 input reservation tokens in total, 904 maximum per chunk | `1b0c8dd8d5af54579249b717a269ac1f8715ff092b4d6304322d2219e7abb138` |

The candidate uses `gemini-embedding-001` with 768 dimensions and the existing `customer-demo-r1` task profile. Wix recovery matches the archived index by exact chunk ID, text, visibility and model profile, and checks cache vectors against the verified index. The staged caches and pending index databases stay local. Reproduce and inspect them with the [local staging commands](CORRECTIVE-IMPLEMENTATION.md#prepare-local-hosted-indexes).

- **GitLab.** Handbook-specific CC BY-SA 4.0 attribution and ShareAlike terms apply. The repository MIT notice and public availability establish neither a separate grant for these passages nor permission under Gemini's submission terms. Keep GitLab local until a new decision records sufficient rights for the exact tier and operations. GitLab remains the employee corpus. [Existing rights analysis](EMPLOYEE-KNOWLEDGE-PROPOSAL.md#source-rights-and-hosted-decision)
- **Wix.** Use the MIT-licensed WixQA inputs with Wix.com AI Research attribution after fresh permission for the exact tier, release, user questions and excerpts. The original wider review was associated with the revoked grant. [Wix source records](../data/corrective/wix/sources.json)
- **Tier.** Paid uses the existing Tier 1 project and shared development ledger. Free uses a separately approved project credential and isolated free quota ledger. Both configurations bind the credential and current project-console limits. Google can use unpaid content for product improvement or human review. Approve each tier and its terms explicitly. [Gemini API terms](https://ai.google.dev/gemini-api/terms) · [Google API terms](https://developers.google.com/terms#b_submission_of_content)

The proposal covers only `generativelanguage.googleapis.com` and the following operations.

1. With separately approved compatibility scope, run one synthetic `generateContent` request using the exact corrective schema and Flash configuration. Confirm provider response version, usage, finish reason, and acceptance of the thinking and output settings. Record how the chosen configuration bounds billed output including thinking. One observed usage count alone establishes no such bound. The previous Flash attempt returned HTTP 400.
2. With indexing scope, use `RETRIEVAL_DOCUMENT` for the exact missing authorized chunks and checkpoint successful vectors with the existing resumable cache. Phase limits cover at most eight Wix calls and, if approved, 3,677 GitLab calls. Resume after quota reset only inside the authorized window and phase limits.
3. In the private browser, require the fixed authenticated account, selected profile, explicit consent and locally supported public question before `RETRIEVAL_QUERY`. Apply screening and the 2,048 wire-input reservation ceiling. Follow with at most one `generateContent` call using revalidated, approved passages. The runtime rechecks the grant, phase, expiry, index and account scope immediately before provider dispatch and rechecks access before returning citations. Exhaustion or failed revalidation closes the path. EKA–EWA HTTP v1 retains its local binding.

## Model configurations and billing assumptions

| Route | Request configuration | Published Standard paid USD per million tokens |
| --- | --- | --- |
| Embedding | `gemini-embedding-001`, 768 dimensions, retrieval document or query task | $0.15 input |
| Routine | `gemini-3.1-flash-lite`, `MINIMAL` thinking, 4,000 input reservation | $0.25 text input, $1.50 output including thinking |
| Complex after compatibility and billing review | `gemini-3.8-flash`, `MEDIUM` thinking, 8,000 input reservation | $0.75 input, $3.75 output through December 31, 2026. $1.50 and $7.50 from January 1, 2027. |
| Configured fallback for both routes | `gemini-3.1-flash-lite`, `MINIMAL` thinking, 4,000 routine or 8,000 complex input reservation | Same as routine |

Generation requests use one candidate, a 2,048-token requested output limit, JSON Schema and the existing native Gemini safety settings. The fallback is selected in the grant configuration. An error, quota limit or missing evidence triggers no second model call. All listed models have a public Free Tier listing, subject to actual project access and regional availability. Confirm exact published tariffs and project-console RPM, TPM, RPD, remaining project balance and region before authorization. The published prices in this table were checked against the December 12 pricing capture. Any grant using these Flash rates must expire before the rate change. [Standard pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [Thinking configuration](https://ai.google.dev/gemini-api/docs/thinking)

The historical provider metadata ledger records a 65,536-token output limit for both generation models. Absent verified evidence of a tighter billed bound, reserve that limit plus 2,048 requested output tokens. A separately reviewed record for the exact route can bind a lower billed ceiling. The ledger retains missing-usage holds, settles validated usage at the approved accounting rates and stops further provider attempts on a limit overrun. The projections below use stated rates plus 10% for accounting reservations, at $0.165/M embedding input, $0.275/M and $1.65/M Flash-Lite input/output, and $0.825/M and $4.125/M Flash input/output. The scheduler uses exact encoded document reservations and the configured maximum per query. Each browser question budgets one embedding and up to one generation.

| Phase | Conditional allowance | Flash-Lite fallback at 67,584 billed-output tokens | Flash route after a verified 2,048 combined billed-output bound |
| --- | --- | ---: | ---: |
| Compatibility | One synthetic Flash request, 4,000 input and conservative unverified output envelope | Separate decision | $0.283 |
| Wix indexing | Eight missing document embeddings | $0.002 | $0.002 |
| GitLab indexing | Up to 3,677 missing document embeddings if rights clear | $0.578 | $0.578 |
| Private engineering | 28 questions, up to 56 provider attempts | $3.194 | $0.431 |
| Protected owner capacity | 32 questions, 64 reserved provider attempts | $3.650 | $0.500 |
| Incremental planning ceiling including eligible indexing | Before adding this to current accounted funds | **$7.43** | **$1.80** |

Use the minimum scope needed for the activation decision. When GitLab remains local, remove the $0.578 indexing allowance and conduct only authorized live Wix verification. Under the fallback, adding a separately authorized $0.283 compatibility attempt to the $7.43 plan would require reconfirming headroom. Under the verified-bound plan, model-specific caps must be supported for each enabled model. Preserve the owner reserve in the cumulative cap and bind the separate owner attempt allowance and phase start. Earlier phases cannot use its funded floor. Free configuration uses a $0 cap with separate project quota and phase counters. It requires evidence that the bound credential cannot incur paid usage. The previous holds remain in the Paid Tier 1 ledger.

## Approval and verification checklist

- Obtain the consolidated decision naming the executable commit, applicable corpus processing permission, exact tier and credential binding, current quota file and tariff evidence, allowed phases, phase limits, cumulative cap, owner floor, expiry and model versions. The grant and existing ledger approval must match. Resolve Flash evidence or choose the configured Flash-Lite fallback.
- Verify the January price boundary, indexing feasibility and daily reset, remaining model quotas, held reservations, and operator funding immediately before an authorized start. Stage work across quota windows only within the approved scope and expiry.
- Conduct up to 28 live engineering checks across the cleared profiles. Cover the five previously incomplete workflows, unfamiliar natural wording, relevant citations, refusals on sensitive inputs and personal records, scenario isolation, consent, expiry, usage and cost. Repeat only failures that require correction. Provide live results for independent Cloud Chat review.
- Activate the separately authorized owner phase after independent review. Owner acceptance and release remain separate decisions. Main, the public replay and cloud deployment remain at their existing revisions.
