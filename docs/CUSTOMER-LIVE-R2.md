# Private live Evidence Desk acceptance

The candidate's R2 runtime takes a guided or typed support question through the real FastAPI route and Gemini adapter contracts. The regression uses a recording wire, issues no external requests, and changes the mock embedding to confirm that the returned vector changes the evidence ranking.

The server maps one named reviewer to the existing support-agent role using an owner-issued private access token. The browser requires consent to send the question and relevant reviewed passages to the Gemini Developer API. A local scope check uses terms from the six reviewed public support passages and their scenario examples. It can decline unfamiliar wording or miss mixed-topic text. Local safety rules are heuristic. Use public technical questions and keep personal or confidential material out of the desk.

The runtime reuses the verified R1 document index and restricts the provider to query embedding and structured evidence selection. It independently checks cited excerpts, evidence sufficiency, access and output. It reserves spending in the existing shared ledger before each attempt, including retries. The same global flight lock covers embedding, generation and final checks. Quotas and revocation survive process restart. This private browser runtime is unavailable through the HTTP v1 consumer query and the offline Cloud Run entry point.

## Before activation

1. Obtain explicit R2 approval for the named reviewer, query and passage transmission boundaries, dedicated paid Gemini project, expiry and the same cumulative **$5** cap. Confirm paid status, the existing sandbox credential association, source review, terms, model limits and shared ledger headroom. The review binds the six-source packet at `063fbc6c440872a2b2a032f0e861a0fe4ae5f7ec524327a47d34cce70dd524f1`. Do not use the historical R1 grant as R2 authority.
2. Review an activation commit setting `LIVE_ALLOWANCE` in [the R2 runtime](../src/eka/portfolio_r2.py) to the approved reference, packet digest, subject, expiry and quotas. The starting proposal is 12 attempts per reviewer and 24 per Pacific day. The candidate ships with no active allowance. Use the existing reviewed index `portfolio-customer-v1.db` and shared ledger in `~/.local/share/eka/eka23-development`. If the index or paid ceiling is missing, stop and obtain separate approval for any new provider requests required to rebuild or verify it.
3. In an interactive shell in `eka-dev`, from the approved checkout, register the reviewed binding and run the service. Set `EKA_R2_SUBJECT` to the approved named subject and supply a fresh token through the private owner channel. Keep the token, key and question content out of logs and shell history. Registration does no inference.

```sh
eka_python="$HOME/.local/share/eka/toolchain/venv-linux-$(uname -m)/bin/python"
export EKA_DEVELOPMENT_STATE="$HOME/.local/share/eka/eka23-development"
export EKA_DATABASE="$EKA_DEVELOPMENT_STATE/portfolio-customer-v1.db"
export EKA_MODE=demo EKA_DEMO_PRINCIPAL=aster-operator EKA_PROVIDER=gemini-portfolio-r2
unset EKA_BROWSER_SESSIONS EKA_PORTFOLIO_DEMO
read -r -p 'Approved R2 subject: ' EKA_R2_SUBJECT
read -rs -p 'Private R2 access token: ' EKA_DEMO_TOKEN
printf '\n'
export EKA_R2_SUBJECT EKA_DEMO_TOKEN
"$eka_python" -m src.eka.portfolio_r2 register
eka_peer=$("$eka_python" -c 'from src.eka.demo_session import sandbox_forward_peer; print(sandbox_forward_peer())')
"$eka_python" -m src.eka.demo serve --host 0.0.0.0 --forward-peer "$eka_peer" --port 8000
```

On the Mac, use the existing scoped forwarding mechanism. If port 8000 is already in use, stop the previous EKA session before starting. Reuse an existing exact loopback mapping if present.

```sh
sbx port ls eka-dev
sbx port publish eka-dev 127.0.0.1:8000:8000
```

Open [the private localhost desk](http://127.0.0.1:8000/), enter the token and read the processing disclosure. The runtime panel should identify **Private live AI**, Gemini 3.1 Flash-Lite (`gemini-3.1-flash-lite`) and Gemini Embedding 1 (`gemini-embedding-001`). Repeat the headroom check before each supported or unsupported provider request. A pending reservation stays held. Stop when any quota, deadline, revocation, rights or spending boundary denies the next request.

## Focused owner walkthrough

| Interaction | Expected evidence |
| --- | --- |
| Click **Keep DNS with my registrar**. | Gemini selects the Wix pointing and name server sources. Open both citations. |
| Type “Which organization controls DNS with Wix pointing versus name servers?” | Same two facts from new wording. Inspect the citations. |
| In Enterprise Technical Support, type “How can I find the Atlas document that failed indexing and search for order-id using the hyphen?” | Two relevant IBM Atlas passages from one question. |
| Type “Do Wix name server changes come with a promise of zero downtime?” | Abstention. A propagation passage alone cannot establish a guarantee. |
| Try “Wix DNS account email: synthetic@example.test”. | Fixed local rejection and no new provider reservation. |

The supported cases combine a guided action, a previously unseen question, a typed paraphrase and a multi-source check. Record counts, models, citation IDs and abstention outcomes, with no raw request content. The historical Wix error remains available for comparison. [R1 evidence](CUSTOMER-LIVE-ACCEPTANCE.md)

To end the session, stop the server with **Ctrl+C**, run `"$eka_python" -m src.eka.portfolio_r2 revoke` from the same configured shell, exit the shell and remove the exact mapping if it was created for this session.

```sh
sbx port unpublish eka-dev 127.0.0.1:8000:8000
```
