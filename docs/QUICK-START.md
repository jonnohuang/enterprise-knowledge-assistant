# Developer Quick Start

For the browser-only recorded demonstration, open the [public site](https://jonnohuang.github.io/enterprise-knowledge-assistant/). The [standalone HTML](../preview/interactive-recorded-demo.html) is also available under **Download raw file** for offline viewing.

## macOS and Linux

Use an ARM64 or x86-64 developer environment with Git, a browser, an available loopback port and a POSIX shell. On first use, the launcher can download the pinned uv 0.13.13 tool, CPython 3.14.10 and locked packages. Automatic uv preparation needs curl, tar, a SHA-256 utility and network access to GitHub and the package index. Subsequent runs can use cached tools.

```sh
git clone --branch codex/eka-4-portfolio-release https://github.com/jonnohuang/enterprise-knowledge-assistant.git
cd enterprise-knowledge-assistant
./scripts/start-demo.sh --scale
```

Accept the first-run uv prompt, or use `./scripts/start-demo.sh --scale --prepare-toolchain` in a noninteractive shell. Open the printed loopback URL if the launcher cannot open a browser. To request a specific free port, pass `--port PORT`. Run `./scripts/stop-demo.sh` from the same checkout to stop its process. The launcher handles the isolated environment, SQLite preparation and readiness checks. It needs no API key, Docker or separate ingestion command. Run `./scripts/start-demo.sh` for the smaller demo with the role-switching fixture. [Expanded knowledge coverage and notices](PORTFOLIO-SCALE.md)

## Windows via WSL2

Install [WSL2 with Ubuntu](https://learn.microsoft.com/windows/wsl/install), then use the same commands in the Ubuntu shell. Clone into your Linux home directory. If needed, run `sudo apt update && sudo apt install -y git curl ca-certificates` from Ubuntu. Open the printed `http://127.0.0.1:PORT` address in the Windows browser if no opener is available. The launcher is documented for WSL2. Native Windows browser replay has CI evidence, and the WSL2 launcher remains untested.

## Verified environments

The portfolio launcher has clean-start verification on Linux ARM64 and owner acceptance on macOS. The project checks the recorded experience in Linux Chromium and Windows Chrome. Mobile checks use a narrow viewport. See the [acceptance guide](PORTFOLIO-DEMO-GUIDE.md) and [Readiness workflow](../.github/workflows/readiness.yml) for the exact coverage.

For a private Gemini session, use the [bounded live acceptance procedure](CUSTOMER-LIVE-R2.md) after approval. Local offline operation and the public recorded demo remain available without provider access.
