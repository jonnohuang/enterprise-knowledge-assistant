# EKA P2-C evaluation

The owner supplied ten reconstructed P2-B2 questions. The historical
owner review reported four acceptable, two incomplete and four failed
outcomes. The wording of that review was reconstructed and the original
raw answers are unavailable. The independently frozen P2-B2 unfamiliar
cohort is reused verbatim.

## Anthropic checkpoint

Claude Haiku 5.5 ran through the authenticated FastAPI browser routes
with explicit public-source consent. The [case results](anthropic-results.jsonl)
combine the latest valid owner and unfamiliar responses. The product
revisions reran four affected owner cases. The other rows reuse
completed responses from the same non-product paths. The owner rubric
admits a useful direct answer despite minor extraneous material. The
unfamiliar rubric requires a verified cue attributed to its frozen
source document.

- Seven of ten owner cases were useful and correct. The 9/10 target
  remains open. The definition and usage answer was fragmented, the
  vacation answer omitted the Workday destination, and the product
  offerings answer omitted the named tiers.
- Six of eight unfamiliar cases passed the strict rubric, matching
  P2-B2. Both unsupported controls abstained. The individual order
  status also abstained locally with zero model calls.
- All 36 citation reopens matched the originally returned sources.
  Real Chromium verified private sign-in, explicit Anthropic consent,
  inline source navigation and expired-session denial. Anonymous,
  cross-origin, invalid-consent and sensitive-input checks failed
  closed. A consent-free question made no provider call.
- The 18 model-assisted requests had median latency of 3.965 s and
  maximum latency of 8.140 s. The earlier P2-B2 cohort had 65.6 s
  median, using a different question mix and the CPU worker.
- The Anthropic ledger at this checkpoint includes the initial
  connectivity request, engineering iterations and browser checks.
  It accounted for $0.0233272, with no unresolved reservations and
  $4.9766728 remaining. No prompt, raw response or browser token is
  included in the published results.

Index generation and HTTP v1 semantics are preserved. Retrieval uses
the existing local hashed-token and FTS5 index with profile-aware
planning, focused search, and procedural neighbor expansion. No
external embedding requests were used.

## Gemini owner candidate

Gemini 3.1 Flash-Lite and Gemini Embedding 1 ran on the original
project through Docker's native credential proxy. Authenticated
metadata checks passed. The existing semantic indexes matched the
locked GitLab and Wix releases (3,677 and 470 chunks). The browser
embedded only the approved question at query time, reused the local
vectors, and performed the sparse and procedural searches in SQLite.

- **8/10** owner questions were useful and correct, up from the
  historical owner recap of 4/10 and the Anthropic checkpoint's 7/10.
  The goal was 9/10. GitLab usage guidance was fragmented. The booking
  answer named Wix Bookings, but added obsolete merchant guidance
  and omitted a clear customer booking path.
- **7/8** unfamiliar questions passed the frozen rubric. Both
  unsupported controls abstained on the final path. The out-of-scope
  control initially surfaced an unrelated domain article and abstained
  after the local topic check. Individual-status questions spent zero
  provider attempts.
- **36/36** citations reopened with matching evidence. Real Chromium
  passed private sign-in, provider consent, citation focus and return,
  and denial after session expiry. The Chromium test verified the
  generation and embedding labels.
- The 18 model-assisted evaluation requests took a median **4.320 s**
  and a maximum **9.525 s**. They used 50 provider attempts and reported
  29,232 input and 5,653 output tokens. Some embedding calls report no
  token usage, so their conservative reservations remain outstanding.
- The separate Gemini ledger includes 60 P2-C attempts and
  **$0.040158900** in P2-C accounting, including **$0.002925900**
  unresolved. Historical and P2-C usage together account for
  **$2.868710750** of the cumulative $5 ceiling, leaving **$2.131289250**.

The case report preserves the first pilot and complete cohort, with
replacements for the targeted vacation, booking and unrelated-question
rechecks. Closing the scope or replacing the sandbox credential does
not clear accounting. No recorded answer was used to score Gemini.
[Gemini case results](gemini-results.jsonl) · [Owner instructions](../../docs/P2-C-OWNER.md)
