# Enterprise Knowledge Assistant

**Turn fragmented enterprise knowledge into reliable, actionable answers.**

EKA is an AI-powered knowledge assistant for support teams and employees. Ask a question about a procedure or a technical problem, see the answer alongside the sources you can access, and know when to escalate because the available documentation falls short.

**[Try the interactive recorded demo](https://jonnohuang.github.io/enterprise-knowledge-assistant/)** · Explore customer support and technical troubleshooting directly in your browser. The experience plays back verified examples and requires no installation, account or API key.

![Evidence Desk showing a cited answer about Wix DNS and one of the supporting passages](docs/images/r18-dynamic-evidence.png)

## Help support teams find and trust the right answer

| Enterprise problem | What EKA helps teams do |
| --- | --- |
| Guidance is spread across documentation, tickets and handoffs. | Find the relevant procedure in one place and give new staff a source they can check. |
| Agents answer repetitive questions and troubleshoot the same issues differently. | Start from shared, reviewed guidance and inspect the steps before responding to a customer. |
| Generic AI can give confident answers when information is missing. | Review the passages behind each answer. When the sources fail to cover the question, route it to a person. |
| Some information is restricted to specific teams. | Retrieve and open evidence under the caller's permissions, including when access changes after an answer. |

The scenarios illustrate potential business value. They use reviewed public documentation in a fictional enterprise tenant.

## Explore the historical recorded workflows

| Scenario | Try this | What to look for |
| --- | --- | --- |
| **Customer Support** | Compare Wix name servers with pointing a domain to Wix. | Open both citations to see who manages DNS under each option. Try the downtime-guarantee question to see abstention. |
| **Enterprise Technical Support** | Investigate a failed IBM Atlas index and check how to search for a hyphenated identifier. | Follow two technical sources. Try the missing DataPower metric to see how EKA handles a gap in the documentation. |

The recorded demo is guided. In the functional app, guided examples and questions you type follow the same retrieval and evidence checks. Private live AI uses Gemini to embed the question and select evidence. The local offline app searches and selects passages deterministically.

## How an answer earns a citation

```text
Guided or typed question
          |
          v
 Screen input and resolve access
          |
          v
 Rank authorized passages in SQLite
          |
          v
 Select passages and check that they support the full question
          |
          v
 Recheck access and exact citations  -->  Cited answer or abstention
```

EKA checks access again when a user opens a citation. Local safety checks screen common sensitive input and unsafe output. In the private live path, the question and selected reviewed passages go to Gemini only after consent and application checks. The model selects passage IDs, and EKA checks the returned citations and renders the source text locally.

## Models, verification and delivery

- **Models and stack.** The private hosted reference uses Gemini 3.1 Flash-Lite and Gemini Embedding 1. Offline mode uses EKA's local hashed-token embeddings. FastAPI and SQLite run locally or in a reproducible non-root Docker image. Provider interfaces keep authorization, retrieval, and citation validation independent of Gemini.
- **What was verified.** The public replay covers two-source answers and missing-evidence abstentions. The functional app exercises dynamic retrieval, role-dependent access and citation revocation. In private live engineering, all 22 reviewed Wix and IBM cases met their final expectations after targeted fixes, including four abstentions. The historical hosted benchmark abstained on **7 of 8** unsupported questions, below its 90% floor. The earlier Wix guarantee error remains documented. Independent engineering review covered the earlier scope. The owner rejected that product in the December 12 session. [Latest live engineering evidence](docs/CUSTOMER-LIVE-SCALE.md) · [Historical evaluation and limits](docs/PORTFOLIO-RELEASE-CANDIDATE.md#one-pass-frozen-holdout)
- **Delivery.** GitHub Pages serves the public recorded experience. A private, authenticated Cloud Run design and an immutable image delivery workflow are prepared. The functional cloud service awaits provisioning approval. [Cloud plan](docs/GCP-DEPLOYMENT.md)

## Developer Quick Start

For engineering initialization, start with [current authority](PROJECT-STATE.md#current-authority--eka-4-checkpoint-a), [architecture](ARCHITECTURE.md), the [targeted addendum](docs/design/eka4-checkpoint-a-r21-closure/ADDENDUM.md), and the [final public freeze overlay](docs/design/eka4-checkpoint-a-r21-closure/EKA-R21-PUBLIC-FREEZE-OVERLAY-v1.json). Retrieve EAEP R21 and current Issue #1 decisions, verify the authorized SHA and branch, and check outstanding gates. For issue-directed work read the latest applicable decision and report scoped results directly to the issue. The examples and live workflow descriptions above describe existing or historical behavior. Installation and hosted execution require applicable current authorization.

The corrective offline candidate opens **Employee Knowledge Assistant** first and
**Wix Customer Support** second. It uses a locally prepared, pinned GitLab public
handbook snapshot for US employees and applicable global guidance. EKA is an
unofficial demonstration. Wix includes the previously reviewed help-center corpus
and additions for product discovery and shopper shipping.

Build and start both profiles using the [corrective implementation guide](docs/CORRECTIVE-IMPLEMENTATION.md#run-the-two-scenarios-locally).
The local browser defaults to deterministic passages and requires no inference API key.
An opt-in local model mode is available with the [approved offline artifacts](docs/LOCAL-RAG.md).
The recorded replay above preserves the earlier portfolio workflows. The
[December 12 owner acceptance](docs/CUSTOMER-LIVE-SCALE.md#owner-acceptance-result)
rejected that earlier product. The corrective Gemini integration has passed recorded-transport checks. Its
[activation proposal](docs/CORRECTIVE-HOSTED-ACTIVATION.md) awaits authorization
and live engineering verification.

## Explore the engineering

[Demo and interview guide](docs/PORTFOLIO-DEMO-GUIDE.md) · [Portfolio-scale corpus and verification](docs/PORTFOLIO-SCALE.md) · [R2 live acceptance](docs/CUSTOMER-LIVE-R2.md) · [Security](docs/SECURITY.md) · [Safety and R3 verification](docs/SAFETY-R3.md) · [HTTP v1 contract](docs/CONTRACTS.md) · [EKA–EWA integration](docs/EKA-EWA-INTEGRATION.md) · [Source provenance](src/eka/portfolio_data/provenance.json) · [Source notices](src/eka/portfolio_data/data-notices.txt) · [Project state](PROJECT-STATE.md)
