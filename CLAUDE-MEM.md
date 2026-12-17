# Optional EKA engineering memory

Use Markdown and Git for non-sensitive continuity. Claude-Mem capture, processing and MCP integration are retired. The P0.9 procedures below are retained as history and confer no authority to restore or use the integration. Keep private evaluation material outside shared memory, sources and Library. See [current project authority](PROJECT-STATE.md).

## P0.9 destination handoff

Sandbox `eka-dev` runs Claude-mem 17.2.5 from an installation staged under
`~/.local/share/eka-claude-mem`. The recovered marketplace lock was transferred
from approved staging with SHA-256
`0c1b675d9a9f26e15e399cf3da41e7f94570e44e5b9b8e3455eb3a0c4f37d0b2`.
The installer copied it from the extracted release to the marketplace.
The private `release/locked-installer-bin/npm` wrapper substituted
`npm ci --omit=dev --ignore-scripts` for the installer's plain npm install,
checked the lock before and after, and rejected other install arguments.
All 29 installed marketplace dependency versions matched the lock. Preserve
the verified input and use the wrapper for any approved reinstall.

The [official Tree-sitter CLI 0.26.9 Linux ARM64 asset](https://github.com/tree-sitter/tree-sitter/releases/download/v0.26.9/tree-sitter-linux-arm64.gz)
was staged after confirming the unpacked executable SHA-256
`0dbc9e41f374a4310d560bcd6ff886dc9d23f40ba7b014ebb6df498f788a1505`.
The verified executable passed `--version` and is on the private runtime path.
Claude-mem's `--setup defer --no-auto-start` path installed the runtime and
launcher while leaving vendor onboarding and IDE registration pending.
Use the project-local registration below for EKA. Keep the
`memory/.settings.json.media-capture-default-on-v1` marker. The installer
created it when it migrated media capture to the enabled default.
The EKA settings were restored to `false` before startup and verified after.

The worker returned HTTP 200 and version 17.2.5 from
`http://127.0.0.1:37777/api/health` in a clean environment without provider
credentials. The worker listened on IPv4 loopback. Host Terminal confirmed
there were no published ports and the scoped Gemini endpoint was already
allowed under default deny.

The owner-only `review/` directory contains these files.

| File | Use |
| --- | --- |
| `hooks.json` | Candidate project hooks for SessionStart (`context`), UserPromptSubmit (`session-init`), PreToolUse (`file-context`), PostToolUse (`observation`), Stop (`summarize`), PostCompact (`post-compact`) and SubagentStart (`subagent-context`) |
| `capture-hook` | Command wrapper for all seven hooks. It exits successfully before launching Claude-mem unless `capture.enabled` exists in the state root. Review the wrapper along with the seven command definitions. |
| `mcp.toml` | Static project-scoped `eka_memory_search` over stdio. The staged Node binary launches the installed 17.2.5 cache's `scripts/mcp-server.cjs`. |
| `worker-env.sh` | Sandbox-local runtime paths, loopback address, port and telemetry/update controls for installer and worker lifecycle commands |

The EKA checkout now has project-local `.codex/hooks.json` and
`.codex/config.toml` sourced from these reviewed files. Both are untracked
and covered by scoped entries in the checkout's local Git exclusions.
Codex resolves `eka_memory_search` and the configured stdio server passed
initialization and tool listing. The server exposes write tools as well as
search. The live worker remains ready and Host Terminal confirmed that the
EKA-scoped credential has been provisioned.

For future credential rotation, use the destination secret source while
capture is paused. In a sandbox administrative
shell reached from Host Terminal, run the following outside capture-enabled
sessions. The prompt suppresses echo and the same-directory replacement
keeps the settings file owner-only.

```sh
python3 - <<'PY'
import getpass
import json
import os
from pathlib import Path
import tempfile
import warnings

with open("/dev/tty", "r") as terminal:
    if not terminal.isatty():
        raise SystemExit("Use an interactive sandbox terminal")
warnings.simplefilter("error", getpass.GetPassWarning)
path = Path.home() / ".local/share/eka-claude-mem/memory/settings.json"
settings = json.loads(path.read_text())
key = getpass.getpass("EKA Gemini key: ").strip()
if not key:
    raise SystemExit("A key is required")
settings["CLAUDE_MEM_GEMINI_API_KEY"] = key
with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
    pending = Path(file.name)
    try:
        json.dump(settings, file, indent=2)
        file.write("\n")
        file.flush()
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)
PY
```

With the capture flag absent, open interactive Codex in the EKA checkout,
mark that checkout trusted, and review and approve all seven hooks using
`/hooks`. Close the approval session. Create the capture flag from an
administrative shell, then open a fresh Codex session in the EKA checkout. To pause for sensitive administration, remove the flag before
opening the administrative session and close active EKA sessions first so
in-flight hook calls can finish. Stop the worker and keep the static MCP server
out of the administrative session. Removing the flag gates hooks. It does
not gate direct MCP calls or cancel queued worker activity.

```sh
cm_root="$HOME/.local/share/eka-claude-mem"
# Pause
rm -f "$cm_root/capture.enabled"
. "$cm_root/review/worker-env.sh"
node "$cm_root/release/package/dist/npx-cli/index.js" stop

# Start after provisioning the credential
node "$cm_root/release/package/dist/npx-cli/index.js" start

# Resume only in an approved EKA session after credential and hook approval
(umask 077 && touch "$cm_root/capture.enabled")
```

PostToolUse can capture tool inputs and outputs across tools. Stop can read the
current turn transcript. Keep credentials, employer data, personal information
and unrelated project content out of enabled sessions. Keep live hooks, MCP
configuration, credentials, logs, databases and backups outside Git.

## P0.9 capture and recovery evidence

Cloud Chat accepted automatic hook capture and cross-session MCP retrieval of
`EKA-MEMORY-CANARY-P09`. The original capture used no explicit memory write.
The configured `eka_memory_search` returned observation `1` and session summary
`S1` through explicit `dumb_search`. Both record that `Z731` indicates a stale
synthetic index and requires a full index rebuild before retrying retrieval.

On 2026-12-09, the bundled 17.2.5 SQLite snapshot helper ran directly in Bun
with a read-only source and a clean environment. It used `VACUUM INTO` and
validated the standalone database with `quick_check`. The source WAL held
3,563,832 bytes. Both canary records were absent from an immutable main-file
read and present in the WAL-aware source read and standalone snapshot.

The acceptance copy is
`~/.local/share/eka-claude-mem/memory/backups/acceptance/claude-mem-p09.db`.
It is 954,368 bytes with SHA-256
`eea49bbae5e1c2545cb44e38dcda90c81593e4456c4bbce6f7a4d89f2af391c2`.
The backup and disposable restore both passed `PRAGMA integrity_check` and
used mode `0600` in owner-only `0700` directories. The restored file matched
the backup hash. SQLite queries confirmed the EKA project in the session,
observation and summary tables and matched both canary records to the source.
The restore directory was removed after verification. Only the SQLite
snapshot was copied. Verification used local SQLite with no worker,
credential provisioning or external inference. The live instance continued
on the same database throughout the drill.

## Backup and restore procedure

The live worker reported 17.2.5, initialized and MCP-ready on
`127.0.0.1:37777`. Its backup status reported `configured: true` and a
next run time. The settings enable a 24-hour interval and retain seven
scheduled snapshots in `memory/backups/auto`. An existing scheduled
snapshot was present. The schedule runs with the worker, and the acceptance
copy is held separately from automatic retention.

1. From an EKA administrative shell, check the loopback worker's
   `GET /api/backup/status` and use `POST /api/backup/run` for an on-demand
   snapshot. Use the bundled snapshot path, which reads committed WAL
   transactions and publishes a standalone database after validation. A
   raw copy of a live database and its sidecars can pair different states.
2. Check the snapshot's owner and mode `0600`, parent mode `0700`, hash and
   `PRAGMA integrity_check` result. Keep backup copies in approved owner-only
   storage. The in-sandbox acceptance copy shares the sandbox's failure
   domain. Off-sandbox retention and recovery were outside this drill.
3. With `umask 077`, create an empty disposable directory with `mktemp -d`.
   Copy only the snapshot into that directory as `claude-mem.db`. Check the
   hash, permissions, standalone database integrity and known EKA records
   through read-only SQLite. The observation is `observations.id = 1` and
   the summary is `session_summaries.id = 1`, displayed as `S1`. Remove the
   disposable directory after validation. Treat the SQLite contents as
   sensitive memory data. Settings and credentials are provisioned
   separately if an actual worker recovery is approved.

The live project hook and MCP files match the reviewed copies and are
locally excluded from Git. The wrapper checks `capture.enabled` before it
executes Claude-mem, and the owner-only flag was present at acceptance.
The pause and resume sequence above was confirmed by inspection. The live
worker and flag were left in place during the recovery drill.

## Deferred vendor onboarding

The local setup state is pending with no choice or completion timestamp.
The bundled SessionStart path emits the setup link for a pending install.
The wizard is optional for the approved EKA hook capture, static MCP
retrieval and SQLite backup and restore. Setup state does gate optional
vendor Work View refresh, so the pending state has effects beyond the
banner. The wizard and accepted settings were left untouched.
