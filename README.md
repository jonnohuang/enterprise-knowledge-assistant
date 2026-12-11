# Enterprise Knowledge Assistant

Support teams lose time searching documentation and risk giving the wrong advice when the answer is incomplete or out of date. EKA gives agents an answer from the sources they can access, with citations they can inspect. When the available evidence falls short, it leaves the decision with the agent.

**[Try the public recorded demo](https://jonnohuang.github.io/enterprise-knowledge-assistant/)** · **[Run this candidate](#quick-start)**

The published replay uses a fictional device scenario. The candidate adds the Wix and IBM workflows below.

## Try a customer workflow

| Scenario | Start here | See where it stops |
| --- | --- | --- |
| **Customer Support** | Help a Wix site owner choose between name servers and pointing. Open both citations to verify who manages DNS with each method. | Ask for a guaranteed downtime window. |
| **Enterprise Technical Support** | Diagnose an IBM Atlas index failure and verify how to search for a term with a hyphen. Inspect the two technical sources. | Ask about the missing DataPower metric. In the offline app, try the escalation handoff as a support agent and then as an escalation lead. |

Both scenarios have seven guided questions. The local demo uses WixQA-derived support notes and NVIDIA TechQA-RAG-Eval excerpts. It is a single-developer portfolio demonstration of support discovery, delivery and authorization. [Source notices](src/eka/portfolio_data/data-notices.txt)

![Evidence Desk showing Customer Support, the name-server versus pointing answer, and an open source excerpt](docs/images/customer-support-evidence.png)

## Quick Start

From a checkout on macOS or Linux (ARM64 or x86-64), run:

```sh
./scripts/start-demo.sh
```

The launcher prepares the pinned Python environment, builds a local SQLite index, picks an available port and opens your browser when a desktop opener is available. In a headless shell, use the URL it prints. The first run needs network access to download uncached tools and dependencies. With uv 0.13.13 missing, accept the prompt for an isolated copy, or use `./scripts/start-demo.sh --prepare-toolchain` in a noninteractive shell. Automatic uv setup uses curl, tar and a system SHA-256 utility. The local workflow requires no API key, Docker or manual database setup.

Stop with `./scripts/stop-demo.sh`. The app binds to loopback and uses port 8000 when available. Use `--port PORT` to require a specific port.

| Mode | What runs |
| --- | --- |
| **Offline Quick Start** | SQLite retrieval, access checks, reviewed passage selection and a fresh evidence lookup. Guided questions exercise a bounded, deterministic answer path. |
| **Recorded replay** | A static website that presents saved answers and citations. [Build the candidate replay locally](docs/PAGES-PREVIEW.md) |
| **Experimental hosted inference** | A separate synthetic sample using Gemini with your key, quotas and billing. [Hosted setup](docs/HOSTED-DEVELOPMENT.md#public-hosted-demo) |

## Architecture

```text
Reviewed sources ── ingest and index ──► SQLite
                                          │
Browser ──► FastAPI ──► authorize and rank passages
   ▲                                      │
   └── cited answer or abstention ◄── verify evidence before release
```

Opening a citation makes a second authorized read against the current index. The API returns the same unavailable response for a citation outside the caller's scope or an unknown citation. The offline browser roles demonstrate these boundaries on sample data.

## Engineering evidence

- See the [portfolio walk-through and verification](docs/PORTFOLIO-V1.md) for customer discovery, guided outcomes, browser checks and the release scope.
- See the [HTTP contract](docs/CONTRACTS.md), [security design](docs/SECURITY.md) and [quality gates](QUALITY-GATES.md) for the implementation boundaries.
- See the [EKA 3 experiment record](docs/PORTFOLIO-RELEASE-CANDIDATE.md) for measured hosted quality and the abstention result that kept that configuration experimental.

[Local development](docs/LOCAL-DEVELOPMENT.md) · [Project state](PROJECT-STATE.md) · [Agent instructions](AGENTS.md) · [Completion checklist](COMPLETION.md)
