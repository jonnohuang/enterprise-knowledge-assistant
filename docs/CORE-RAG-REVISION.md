# EKA 4 core RAG revision

The owner walkthrough on [c55e11b](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/c55e11bdb6f913982c02541d28a47df28c5a7867) demonstrated live Gemini, citations, and responsive browser controls. The owner withheld product acceptance because several answers read like search excerpts, omitted steps, or abstained on a supported question. The session was closed and its binding revoked. The walkthrough executable remains the rollback point.

The revised executable is [ca79c0b903912278e755ccaf89acc56dbd73ed83](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/ca79c0b903912278e755ccaf89acc56dbd73ed83). It reuses the 3,677 GitLab and 470 Wix vectors. This revision made zero provider calls.

## Walkthrough findings

| Workflow | Baseline finding | Revised local evidence |
| --- | --- | --- |
| GitLab company and products | Relevant excerpts were fragmented by rendering. The short sales question was restricted to an overview document and favored internal product strategy. | Rank the company definition and offerings separately. A focused sparse channel surfaces the existing Free, Premium, and Ultimate discussion. |
| Work computer help | The answer described the helpdesk's remit. Its general contact instructions were present in the corpus and did not reach the answer. | Scope an additional sparse search to organization-wide IT guides. The context contains the Compass contact route for the original and independently worded requests. |
| Planned vacation | Retrieval offered leave-related preparation material without the standard PTO workflow. | The flexible PTO procedure brings Workday steps and manager coordination into context. A policy description alone cannot establish procedural coverage. |
| US parental leave | The family-event wording missed the filing intent. Tilt navigation and entitlement text reached the answer without the official submission instruction or an incomplete label. | The context includes entitlement, the applicable pay section, and the US Tilt filing step through Okta. The verifier distinguishes an administrator description from a filing instruction and excludes different leave types. |
| Wix overview plus capabilities | The local gate required lexical support for each clause. The dependent capabilities clause had zero topical terms after normalization, so the request stopped before embedding. | The plan carries Wix into the dependent clause. Both the original and a differently phrased overview admit. A named, unrelated second question still fails the local gate. |
| Wix overview and checkout shipping | Both already offered useful evidence. | Local fixtures retain a product-family answer and a conditional shopper answer with merchant settings excluded. |

The replay separated the local gate, sparse and dense ranks, reranking, and offered context. Stored document vectors supplied controlled dense signals. The actual owner query vectors and synthesis drafts were unavailable. The recorded outcomes and reproducible local traces support the diagnosis without assigning an unobserved failure to Flash-Lite.

## Engineering decision

The hosted browser makes a deterministic plan for up to four material parts. A dependent clause inherits its topic, and explicit new topics still need local support. Retrieval uses one query embedding, reciprocal rank fusion, bounded per-part sparse channels, and applicability checks. Context selection reserves room for part anchors, missing procedural or policy evidence, and relevant neighbors within the existing 4,000 and 8,000 input reservations.

The provider can return a short statement, a question part, and a stable source-segment ID. The server revalidates the source against the authorized build, then checks whether the wording preserves an eligible source sentence or step. Narrow transformations preserve actors, actions, scope, order, quantities, and conditions. The validator rejects unknown IDs and wording it cannot support. A rejected statement can fall back to a relevant source segment. Independently checked coverage decides whether to answer, show a partial answer, clarify, or abstain. The browser displays numbered inline citations and lists as text.

Earlier generated claims depended on model-copied quotations. In captured drafts, noncontiguous spans and ancillary fields could cause useful support to be discarded. Exact quote membership also did not establish a claim's meaning. Stable segment IDs retain exact citations while source wording and applicability are checked independently. The checks are conservative heuristics. A valid paraphrase can still fall back to a source excerpt, and an otherwise useful answer can omit nuance.

The revision allows one embedding and one Flash-Lite call at most. A hosted query planner or second verifier would add cost and latency while leaving the corpus limits and deterministic access checks in place. Keep Flash-Lite for the focused live check. HTTP v1 continues to use its deterministic path. [EKA–EWA contract](CONTRACTS.md) · [Prior grounding correction](CORRECTIVE-RAG-QUALITY-R1.md)

## Local verification

All eight owner examples ran through the locked indexes with controlled answer fixtures. Six returned as answered. The PTO and parental-leave fixtures returned useful policy passages with visible partial outcomes when the drafted wording failed to preserve qualifications. Six earlier Gemini selections were replayed locally across PTO, onboarding, expense receipts, bookings, and the two shipping audiences. The captured selections are historical Gemini evidence. The new natural-language answers are fixtures.

- In a Wix fixture, the checked statement “Customers can use Wix Bookings to schedule services such as appointments, classes and courses” retained a citation to the original product-family passage.
- The vacation context moved from a parental-leave PTO supplement to the normal Workday procedure and the planning and coordination section. A fixture that supplies only the PTO definition stays partial.
- All **590** locked tests and six credential-free evaluation gates passed. Recording tests cover unsupported guarantees, changed conditions, reversed actors, forged IDs, year separation, US filing, team purchasing, consent, and revoked access. Chromium checks cover timeout recovery, inline citations, accessible lists, and text-only rendering. The standalone recording remains usable.

The GitLab handbook describes product tiers and public procedures. It cannot establish current sales terms, individual eligibility, actual leave balances, or request status. The Wix snapshot cannot determine eligibility for a specific order. Show the supported information with a limitation and authorized source links when these details are unavailable.

## Proposed live verification

Use eight engineering questions and at most sixteen provider attempts in one short window. Preserve zero provider attempts for authentication, privacy, consent, and cross-profile denials.

- **GitLab, five questions.** Ask what a customer gets from the platform and tiers, how to find help for a malfunctioning work computer, how to coordinate and log a planned vacation, how US parental eligibility and pay relate to filing, and where to start a shared software purchase.
- **Wix, three questions.** Ask what a new service business can do with Wix, what a shopper should check if shipping is still charged, and how a merchant lets clients book a consultation.

Per question, reserve at most 2,048 embedding input tokens, 8,000 generation input tokens, and 67,584 billed output tokens including the 2,048 visible output limit. The proposed maximum reservation is **$0.92** using the previously approved conservative rates. Existing server and browser deadlines apply. The new authorization must bind the exact executable and verify current funding, tariffs, ledger and unresolved holds, both manifests, quotas, source rights, and expiry. The old owner grant is closed. Preserve its verified unused allowance and spending protection for a separate owner-only decision.

## Code-reading guide

1. Trace the split between hosted browser requests and HTTP v1 in the API. Follow KnowledgeEngine.query through authorization, the local gate, retrieval, synthesis, and the final evidence readback. [API](../src/eka/api.py) · [Knowledge engine](../src/eka/knowledge.py)
2. Follow the plan into ranking and context selection. Read search_snapshot from authorization through rank fusion and the SQLite build recheck. Ask which evidence a focused search can add. [Retrieval](../src/eka/retrieval.py)
3. Follow SynthesisInput into CorrectiveRuntime.check_generation. Trace the returned segment ID through resolve_answer and the separate coverage check. Compare citation integrity, wording support, applicability and completeness. [Provider boundary](../src/eka/knowledge_hosted.py) · [Grounding](../src/eka/knowledge_grounding.py) · [Applicability](../src/eka/knowledge_applicability.py)
4. Read renderClaims and reopen a citation. Use the recording tests to see what the user reads when a claim fails verification or procedural evidence is missing. [Browser](../src/eka/ui/ui.js) · [Recording tests](../tests/test_knowledge_hosted.py)
