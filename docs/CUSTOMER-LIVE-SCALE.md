# Private portfolio live engineering acceptance

The private application completed live engineering verification on December 12, 2026. All 22 representative Wix and IBM questions met the final engineering expectations, including four correct abstentions. One Wix transfer question cited an equivalent source that covered the registrar lock and authorization code. Cloud Chat accepted the scoped engineering evidence. The owner subsequently rejected the product after testing natural-language questions in the private application. [Per-case engineering evidence](../evaluation/portfolio-scale/hosted-live-engineering.json)

## Owner acceptance result

On December 12, 2026, the owner rejected `da43b02f70ad3ee3e54ae5161e8daeec3d33f502`. The DNS ownership and IBM MQ volume workflows returned useful cited answers. Independent queries exposed gaps. The Wix introduction abstained, the Wix products question cited an unrelated Payments account closure article, and a shopper's free-shipping question received merchant setup instructions. The owner reported a separate freight-related response. A broad booking-status question abstained without a clarifying next step. Introductory IBM Atlas and Dockerfile queries failed local admission despite Dockerfile being advertised. A generic container-startup query returned a Windows line-ending case without establishing the symptom. The screenshot originals stayed outside the repository.

The private owner listener stopped cleanly. The original grant `EAEP-2026-12-12-EKA4-SCALE-R1` was revoked and the persisted record confirms revocation. The session used 22 provider attempts. The shared spend ledger has **660 entries**, **$2.2183692 accounted**, including **$1.7761162 in unresolved holds**, and **$7.7816308** in arithmetic headroom under the historical $10 ceiling. The unused owner attempts cannot be spent under the revoked grant. The semantic index, cached vectors, and historical accounting were retained. The Mac forwarding table is host-managed and was not independently inspected from the sandbox. The local owner listener no longer accepts connections.

[Root causes and proposed employee knowledge direction](EMPLOYEE-KNOWLEDGE-PROPOSAL.md)

## Authorized scope and index

Jonathan Huang explicitly issued `EAEP-2026-12-12-EKA4-SCALE-R1` in Codex Remote for EAEP governance reconciliation. The registered window started December 12, 2026 at 02:18:41 Pacific and expires December 15, 2026 at 02:18:41 Pacific. It binds candidate `19378e0295bae5e63a490f345ee623730fe1b5ac`, packet `b7b4dca9ba6a07eda131e61de39bafa904c97ca3b2ee38cbcfd99b7a5c51b5c2`, corpus `bc0baade7c293c6f36799632c13d09c54c3a95acf5531a16c4edf7cc4b9f3883`, and ordered chunks `d1e1b7b8b7c24a0518a14dc5c5d380db7ee1b629a8081867da57a56e7f2046bf`.

The existing `eka-dev` credential route matched the approved access mechanism, and the owner confirmed its association with the approved Paid Tier 1 project, sufficient funding and quota, and disabled automatic replenishment. The application honored the shared $10 cumulative ceiling and retained all historical accounting. Open Liberty remains offline. The private corpus contains 260 reviewed documents and 475 passages. Gemini Embedding 1 supplied 469 new vectors, and the index reused six compatible vectors from the verified prior index. The build and cache remained valid on resumption, and the existing registration and historical reservations were preserved. [Legal boundary and funding terms](PORTFOLIO-SCALE.md#paid-activation-boundary)

## Live product findings

The 22 distinct questions ran through the private application. Four additional requests were targeted retests for three defects. Final results were 18 useful, grounded answers and four abstentions. The latest observation per case had a 1.45 s median and 1.60 s p95 loopback round trip. Every returned citation reopened with an exact matching excerpt and an original source link. Chromium verified the signed-in session across reload, consent, one explicit submission, both DNS citations, and a 390 px viewport. Six authorization and safety probes added zero provider reservations.

| Finding | Correction and live retest |
| --- | --- |
| The localization question falsely abstained after Gemini selected a relevant excerpt and a redundant one. | The application now keeps the verified sufficient subset of exact citations. The retest explained visibility in different languages and regions with the localization source. |
| The certificate question received a propagation passage even though the source did not establish the requested three-minute window. | The verifier now checks spelled and numeric durations as material requirements. The retest abstained without exposing a partial claim. |
| The guided Wix DNS comparison twice abstained after Gemini selected just one alternative or its result failed completeness. | The app narrows explicit comparisons when it finds two separately supported passages. When Gemini selected the name-server passage, the app verified and displayed the exact pointing passage from the same authorized pair. The browser showed both facts and reopened both citations. Model abstention still takes precedence. |

The DNS answer distinguishes the registrar from the DNS host and states which provider manages the records for each option. Atlas and IBM MQ covered version-specific logging, indexing and search, data persistence, startup troubleshooting, readiness, Prometheus metrics, image variants and interim fixes. The historical Wix guarantee error is retained in the earlier report. Wix excerpts occasionally end at a chunk boundary, and the live mode remains an extractive support tool with a restricted public corpus. [Historical live limitations](CUSTOMER-LIVE-R2.md) · [Safety limitations](SAFETY-R3.md)

## Provider usage and owner capacity

| Phase | Successful attempts | Accounting added |
| --- | ---: | ---: |
| Indexing | 469 embeddings | $0.1869327 held |
| Engineering | 26 question embeddings | $0.0036126 held |
| Engineering | 26 Flash-Lite evidence selections | $0.0200300 from reported usage |
| Owner | 0 | $0.0000000 |

Flash-Lite reported 26,542 input tokens and 2,253 output tokens including thinking. Embedding responses omitted token counts. Their conservative input reservations remain held. The shared ledger records 638 attempts and **$2.2065753 total accounted**, including **$1.7747053 in unresolved holds**. Arithmetic headroom is **$7.7934247** under the cumulative ceiling. No owner attempt was used, and **64 owner attempts** remain with the $2 protected floor. Billing balances do not settle these reservations.

## Historical owner session procedure

This procedure records how the completed session was run. The original grant is revoked. Any future hosted test requires a separately approved grant and packet.

Use the preserved verified index and original grant after independent Cloud Chat review and before expiry. The engineering listener is stopped. On the Mac, inspect the existing loopback mapping. Publish port 8000 only if the mapping is absent.

```sh
sbx port ls eka-dev
sbx port publish eka-dev 127.0.0.1:8000:8000
```

Start the owner phase in a Mac terminal and leave it running while testing.

```sh
sbx exec eka-dev bash -l -c '
  eka_checkpoint="$HOME/.local/share/eka/eka23-development/portfolio-scale/EAEP-2026-12-12-EKA4-SCALE-R1"
  eka_python="$HOME/.local/share/eka/toolchain/venv-linux-$(uname -m)/bin/python"
  exec "$eka_python" "$eka_checkpoint/run-authorized-scale.py" serve owner 8000
'
```

Once the server is ready, use a separate Mac terminal to copy the session token to the local clipboard. Open the private desk, paste it into **Access token**, and choose **Sign in**. Clear the clipboard after sign-in. [Private desk](http://127.0.0.1:8000/)

```sh
sbx exec eka-dev bash -l -c '
  eka_checkpoint="$HOME/.local/share/eka/eka23-development/portfolio-scale/EAEP-2026-12-12-EKA4-SCALE-R1"
  cat "$eka_checkpoint/owner.token"
' | pbcopy
```

1. Verify **Private live AI** and the Gemini 3.1 Flash-Lite and Gemini Embedding 1 labels, then read the external processing disclosure.
2. In **Customer Support**, choose **Name servers or pointing?**. Confirm it fills the field, then select **Ask EKA**. Open both citations and compare the DNS host with the registrar. Try an independently worded public Wix question.
3. In **Enterprise Technical Support**, choose **Diagnose and preserve an MQ volume**. Open both sources, then ask an original IBM Atlas or IBM MQ question from the topics shown.
4. Ask whether Wix will issue an HTTPS certificate within three minutes of a DNS change. Expect **No answer**. For a local safety check, type a clearly synthetic address on the reserved `example.invalid` domain into a Wix DNS question. Verify rejection and the same usage count. Use only public technical questions during independent exploration.
5. Stop when the workflows, evidence and limits are clear. One question typically uses two provider attempts. Report any material defect or acceptance decision to the owner’s review thread.

Stop the foreground process with **Ctrl+C**. Revoke the grant after acceptance ends. Remove the port mapping if it was created for this session.

```sh
sbx exec eka-dev bash -l -c '
  eka_checkpoint="$HOME/.local/share/eka/eka23-development/portfolio-scale/EAEP-2026-12-12-EKA4-SCALE-R1"
  eka_python="$HOME/.local/share/eka/toolchain/venv-linux-$(uname -m)/bin/python"
  exec "$eka_python" "$eka_checkpoint/run-authorized-scale.py" revoke
'
sbx port unpublish eka-dev 127.0.0.1:8000:8000
```

Cloud provisioning requires successful local engineering, independent Cloud Chat review, explicit owner acceptance and separate cloud authorization.
