# Enterprise Knowledge Assistant

When a customer opens a support ticket, finding the right procedure can take longer than applying it. EKA brings the relevant guidance and its sources into one workspace. An agent can verify each answer, then escalate questions the available evidence cannot resolve.

**[Try the interactive recorded demo](preview/interactive-recorded-demo.html)**

Candidate preview · On GitHub, choose **Download raw file**, then open the downloaded HTML in your browser. It needs no installation, account or API key. The demo plays back recorded offline results, including citations and abstentions.

## Try a customer workflow

| Scenario | Try this first | What it demonstrates |
| --- | --- | --- |
| **Customer Support** | Compare name servers with DNS pointing for a Wix site. | See who manages DNS under each option, then inspect both source notes. Ask for a downtime guarantee to see when EKA abstains. |
| **Enterprise Technical Support** | Triage a failed IBM Atlas index and verify a search containing a hyphen. | Follow two technical citations. Ask about a missing DataPower metric to see why related MySQL guidance is insufficient. |

The two categories share a fictional tenant. The offline app adds a role-change exercise that shows what happens when a caller loses access to an escalation citation.

![Evidence Desk showing a dynamic two-source Wix answer, its offline runtime and an open citation](docs/images/r18-dynamic-evidence.png)

## How EKA works

```text
Customer question
       │
       ▼
FastAPI → authorize → rank eligible passages in SQLite
                                        │
                                        ▼
                 Select evidence → verify citations and access
                                        │
                                        ▼
                              Cited answer or abstention
```

Opening a citation triggers a fresh authorization check in the functional app. The recorded demo displays saved outcomes and public passages. Each mode identifies its execution engine in the interface.

## AI and engineering stack

- **Offline app** · FastAPI, SQLite and local 64-dimensional EKA hashed-token embeddings. Guided and typed questions share dynamic retrieval. The desk selects supported passages or abstains and can show related search evidence for inspection.
- **Gemini integration** · The implemented hosted reference uses Gemini 3.1 Flash-Lite and Gemini Embedding 1 through the Gemini Developer API. The customer-data path is private and approval-bound. The recorded demo shows its offline origin.
- **Portable implementation** · The provider interface keeps ranking, authorization and citation checks separate from Gemini. The project has a reproducible non-root Docker image. GitHub Pages publication and private Cloud Run hosting have separate approval steps. [Deployment plan](docs/GCP-DEPLOYMENT.md)

## Verified engineering evidence

- The customer replay contains 13 recorded outcomes, covering two-source answers and missing-evidence abstentions. The live offline app verifies role changes and rejects old citations after access is lost. The guided workflows exercise a bounded catalog. [Portfolio verification](docs/PORTFOLIO-V1.md)
- The frozen EKA 3 hosted evaluation abstained on **7 of 8** unanswerable cases, below its **90%** engineering floor. Independent semantic validation is pending. [Hosted evaluation](docs/PORTFOLIO-RELEASE-CANDIDATE.md#one-pass-frozen-holdout)

## Run locally

### macOS or Linux

```sh
git clone https://github.com/jonnohuang/enterprise-knowledge-assistant.git
cd enterprise-knowledge-assistant
./scripts/start-demo.sh
```

For this candidate, run `git switch --track origin/codex/eka-4-portfolio-release` after cloning and before launching. Use an ARM64 or x86-64 shell with Git and a browser. The first run downloads uncached tools and packages. Automatic uv bootstrap requires curl, tar and a SHA-256 utility. Accept the prompt for the pinned uv or pass `--prepare-toolchain` in a noninteractive shell.

The launcher installs pinned CPython in an isolated environment, initializes SQLite, selects a free loopback port and opens an available browser. If an opener is unavailable, open the printed URL. Stop with `./scripts/stop-demo.sh`. The offline path needs no API key, Docker or database setup.

### Windows via WSL2

The recorded HTML opens directly in a browser. For developer execution on Windows, install WSL2 with Ubuntu, then use the Linux commands in the Ubuntu shell. If Ubuntu lacks Git or curl, install them with `sudo apt update && sudo apt install -y git curl ca-certificates`. Use the printed `http://127.0.0.1:PORT` URL in your Windows browser if the launcher does not open one. The WSL2 steps are documented for developer use. The acceptance guide tracks verified environments. [WSL installation](https://learn.microsoft.com/windows/wsl/install) · [Acceptance guide](docs/PORTFOLIO-DEMO-GUIDE.md)

## Technical documentation

[Demo and interview guide](docs/PORTFOLIO-DEMO-GUIDE.md) · [Replay publication](docs/PAGES-PREVIEW.md) · [Source notices](src/eka/portfolio_data/data-notices.txt) · [Provenance manifest](src/eka/portfolio_data/provenance.json) · [HTTP contract](docs/CONTRACTS.md) · [Security](docs/SECURITY.md) · [Hosted development](docs/HOSTED-DEVELOPMENT.md) · [Project state](PROJECT-STATE.md)

[Dynamic retrieval, local safety and R2 proposal](docs/DYNAMIC-CANDIDATE.md)
