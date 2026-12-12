# Bounded Wix live engineering handoff

**Review requested from EKA Cloud Chat.** Engineering is closed. The owner phase remains unopened. Review the successful workflows and the two unresolved failures in the corrected build before deciding whether to proceed with owner testing. [Per-question evidence](../evaluation/corrective/wix-live-engineering-r1.json)

The subsequent [combined handoff](CORRECTIVE-COMBINED-LIVE-R1.md) records the local Wix corrections and the single combined owner session required for GitLab and Wix. The operating instructions below describe the historical Wix-only checkpoint.

## Scope and preflight

The owner approved `EAEP-2026-12-12-EKA4-CORRECTIVE-R1` for Wix only against [candidate 2847e00](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/2847e000b60ae96ab36cb48a814377a6ea56320b) and [executable 3b9fce1](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/3b9fce1cf2020af5fe5ea780c3b4f0fff9292d61). The phase bindings use the same cap, owner floor, credential, quota snapshot and Wix manifest. The engineering correction was rebound to [8a8b2d5](https://github.com/jonnohuang/enterprise-knowledge-assistant/commit/8a8b2d5e3b949d69c60b67053ecc61bc3e3a5288) with six remaining questions and twelve provider attempts. The phase change preserved the original window.

- Activation began **December 12, 2026 at 12:59:13 p.m. Pacific**. The window expires **December 15, 2026 at 12:59:13 p.m. Pacific**, subject to earlier revocation, exhaustion or completion.
- The Wix outbound manifest matched `1b0c8dd8d5af54579249b717a269ac1f8715ff092b4d6304322d2219e7abb138`. All 470 exact inputs passed eligibility and size checks. WixQA attribution and MIT terms remain in the source records. The owner approved submission of these inputs and the bounded public question and evidence scope under Gemini Paid Services terms.
- The owner confirmed current funded capacity and quota for the dedicated Paid Tier 1 project. A current private AI Studio capture corroborated the funding check. The existing sandbox credential route and owner-supplied project-console quota evidence matched preflight. The accounting figures below come from the application ledger.
- The provider destination was `generativelanguage.googleapis.com`. The run used an incremental accounting cap of $2.80 within the $10 historical ceiling and a protected $1.37 owner floor. Using the approved reserve rates and the 67,584-token generation hold, the exact compatibility, document indexing and ten-question engineering envelopes came to $1.422224320 combined. Adding the protected owner floor gives $2.792224320. The $1.37 reserve covers twelve worst-case Flash-Lite questions at $1.368618240. [Tariffs and model limits](CORRECTIVE-HOSTED-ACTIVATION.md#model-configurations-and-billing-assumptions)
- GitLab retained its separate offline profile and all 208 documents. The private browser advertised offline execution for Employee Knowledge and live Gemini execution for Wix. Six local access, consent, privacy and profile tests made zero provider attempts.

## Flash and Wix indexing

The one synthetic Flash 3.8 request accepted the corrective schema, `MEDIUM` thinking and requested 2,048 output tokens. Gemini returned HTTP 200, model version `gemini-3.8-flash`, `STOP`, 168 input tokens, 62 visible output tokens and 163 thinking tokens. The synthetic draft failed local citation validation. The API response also supplied no evidence of a tighter maximum billed-output bound. Wix engineering used `gemini-3.1-flash-lite` with `MINIMAL` thinking for both routine and complex routes.

All **462** compatible Wix vectors were reused, including the three recovered from the old verified index. Exactly **eight** new document embeddings completed and the published local semantic index verified with **470** vectors. The previous index and cache remain available.

## Live product results

Ten questions used eighteen provider attempts. Nine questions reached Gemini embeddings and generation. The ambiguous shipping query clarified locally. The local sparse gate admitted every submitted question that was intended for hosted retrieval. The unfamiliar appointment question exposed a later ranking and context failure.

| Probe | Result |
| --- | --- |
| Wix introduction, product families and downloadable products | Three false abstentions on the original executable. Gemini returned structured drafts with a finished status. Local citation validation withheld the answers. The initial drafts were unavailable for detailed replay. |
| Shopper shipping | The original trace established the defect. Gemini supplied exact support spans and also populated its ancillary message field. The local validator rejected the answer. The correction discards ancillary message text for an answered result while retaining exact span and safety checks. A captured draft passed replay and the manual live retest answered with seller-specific eligibility and checkout guidance. |
| Merchant free-shipping threshold | The correct setup article reached Gemini. The returned quote altered whitespace and failed the literal-span check. The workflow remains a false abstention. |
| Unfamiliar booking phrasing | The question passed the sparse gate, but the generation context offered an iDEAL Payments passage instead of Wix Bookings. The model abstained, and the application classified its draft as unverified. |
| Conditional Wix DNS setup | Passed. The answer distinguished the current DNS host under pointing from Wix managing DNS under Wix name servers. Claim-level citations reopened successfully. |
| Shipping clarification | Passed locally. The application asked whether the user was a shopper or configuring a store, with zero dispatches. |
| Product families and digital downloads retest | Partial. The answer gave a supported description of Wix and correctly identified Wix Stores for digital sales. It omitted other named product families. |

The corrected executable yielded two complete live answers, one partial live answer, two false live abstentions and one correct local clarification. All returned citations reopened under Wix, and each returned 404 under the employee profile. The evidence includes response versions, routes, tokens, latencies, per-attempt accounting and citation assessments. Gemini embedding responses omitted usage, so the applicable reservations stayed held.

## Ledger and owner handoff

| Phase | Provider attempts | Accounted | Unresolved holds included |
| --- | ---: | ---: | ---: |
| Synthetic compatibility | 1 | $0.001066725 | $0 |
| Wix indexing | 8 | $0.001064745 | $0.001064745 |
| Wix engineering | 18 | $0.006930935 | $0.000654885 |
| Owner verification | 0 | $0 | $0 |

The incremental accounting was **$0.009062405**. The shared paid ledger has **687 entries**, **$2.227431605 accounted**, including **$1.777835830 unresolved**. All 1,007 pre-activation attempt records and their accounting and phase companions retained their fingerprints. The previous Scale grant remains revoked. Compatibility, indexing and both engineering bindings are closed, and all three engineering loopback ports were checked after shutdown. The owner binding has no ledger registration.

Keep **12 owner questions, 24 provider attempts and at least $1.37** protected. Engineering exhausted its question allowance. The two unused engineering provider attempts convey no further question allowance. Before opening the owner phase, obtain Cloud Chat's independent acceptance of the corrected executable and this evidence. Recheck the expiry, current funding, quota evidence, owner reserve and verified Wix index. Explicitly disclose the remaining merchant citation and booking retrieval failures during review.

After acceptance, record its review URL and executable in the existing private activation directory as `cloud-chat-review.json`. The owner runner requires `decision` equal to `accepted`, `reviewed_executable` equal to the corrected executable shown above, and `review_url` for the independent review. This private file stays outside Git. Start the owner listener from the repository in `eka-dev`.

```sh
PYTHONPATH="$PWD" uv run --locked python var/corrective-activation-r1/run.py serve --phase owner --port 8802 --forward
```

On the Mac, inspect the `eka-dev` port mappings and publish a loopback mapping if needed.

```sh
sbx port ls eka-dev
sbx port publish eka-dev 127.0.0.1:8802:8802/tcp
```

Use the private owner token created by the listener to sign in and enable the Wix processing disclosure. Verify the displayed remaining attempts and expiry before submitting a question. Keep the token in the private environment or local clipboard. Stop the listener after the session and close the owner binding when testing finishes. [Owner browser](http://127.0.0.1:8802/)
