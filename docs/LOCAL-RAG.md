# Run the opt-in local RAG browser

The corrective browser supports an opt-in local model on the reviewed Linux ARM64
sandbox. It uses the same SQLite profiles and browser session. Individual request
and order status require their system of record. Open the inline citations to
check the evidence for a complete or partial answer. [Corrective profile setup](CORRECTIVE-IMPLEMENTATION.md#run-the-two-scenarios-locally)

## Approved artifacts

Supply a JSON manifest containing paths to the exact llama.cpp `b13304`
archive, Qwen3-4B-Instruct-2507 Q4_K_M model, and privately extracted ARM64
`libgomp.so.1.0.0`. Relative paths resolve from the manifest directory.
The application checks all three SHA-256 digests and requires an unprivileged
Linux ARM64 process with Bubblewrap. Keep these artifacts outside the checkout.
The archive's server and RPC files are excluded from the inference worker.
[Runtime and model pins](../evaluation/framework-p2/README.md#required-approval) · [OpenMP package](../evaluation/framework-p2-b1/README.md#approval-to-resume)

```json
{
  "runtime_archive": "/path/to/approved/llama-b13304-bin-ubuntu-arm64.tar.gz",
  "model": "/path/to/approved/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
  "openmp_library": "/path/to/private/extraction/usr/lib/aarch64-linux-gnu/libgomp.so.1.0.0"
}
```

In the reviewed sandbox, run from the checkout in an isolated network namespace.
The inner user mapping runs the application with the sandbox user's UID 1000.
The outer namespace enables loopback for the browser without an external route.

```sh
unshare -Urn sh -eu -c '
  ip link set lo up
  test -z "$(ip route show)"
  exec unshare --user --map-user=1000 --map-group=1000 \
    env -i PATH=/usr/bin:/bin "$@"
' eka-local /path/to/locked/venv/bin/python -B -m src.eka.demo serve \
  --knowledge-profiles /path/to/reviewed/profile-root \
  --local-rag /path/to/artifacts.json --port 8000
```

Open the loopback browser in that namespace at [http://127.0.0.1:8000](http://127.0.0.1:8000).
Use a browser launched in that same namespace. To start both processes there,
replace the Python command in the example with an interactive shell, then
start the server in the background from that shell and open Chromium on the
loopback address. A host browser outside the namespace cannot reach this
listener. Use the automated Chromium flow below in a headless sandbox.

The mode label reads **Local AI knowledge assistant**. Ask a general question
such as “Which web browser should I use for GitLab company work?” Open an
inline citation to inspect the source. Switch to Wix to ask about documented
procedures or confirm that EKA cannot check a particular order's status.
The app processes one model query at a time and keeps the evidence endpoints
available while it generates. If your 30-minute session expires, reload the
page to start a new session, then ask the question again to reopen its citations.

The model runs in a further network and mount namespace. The worker gets
the reviewed executable, required libraries, the read-only model, and prompt
and output pipes. The worker's seccomp filter denies socket, socket-pair
and io_uring creation. The app passes only question information during planning
and revalidates authorized evidence before sending it for synthesis.

To roll back, stop the process and run the same command without `--local-rag`.
The existing HTTP v1 query and evidence routes use the deterministic
path. [HTTP v1 contract](CONTRACTS.md)

## Evaluation

The runner exercises the regular browser HTTP query and evidence routes with
the real local model. Run it in the same loopback-only namespace as the app.
It accepts the locked local catalog, the preserved P1 evaluation directory,
the artifact manifest, and temporary output paths.

```sh
/path/to/locked/venv/bin/python -B -m evaluation.framework-p2-b2.run \
  --catalog /path/to/reviewed/profile-root \
  --p1 /path/to/p1-worktree/evaluation/framework-p1 \
  --artifacts /path/to/artifacts.json \
  --output /tmp/eka-b2-results.jsonl --scratch /tmp/eka-b2-scratch \
  --cohort p1 --cohort b1 --cohort unfamiliar
```

The optional `--private-debug` records excerpts and raw model output in the
private scratch directory. Publish the redacted result rows. To exercise the
real browser from the same namespace, run the Chromium check. It starts and
stops its own local server.

```sh
EKA_BROWSER_MODE=local-rag \
EKA_CHROME=/usr/bin/chromium \
EKA_PYTHON=/path/to/locked/venv/bin/python \
EKA_BROWSER_LOCAL_RAG=/path/to/artifacts.json \
EKA_BROWSER_KNOWLEDGE=/path/to/reviewed/profile-root \
node scripts/hosted-browser.mjs
```

[Evaluation cases and report](../evaluation/framework-p2-b2/)
