# Private Vertex activation handoff

## Exploratory owner product testing

Run this once from a fresh Mac Terminal when ready. Registration and startup use the existing renewable Vertex binding. The launcher prints the fixed UTC expiry and opens the private browser after the relay is ready.

```sh
(
  set -eu
  umask 077
  export EKA_ACTIVATION_CHECKOUT=/tmp/eka-vertex-owner-product-7851875327
  launcher=$(mktemp /private/tmp/eka-owner-product.XXXXXXXX)
  trap 'rm -f "$launcher"' EXIT
  sbx exec -w "$EKA_ACTIVATION_CHECKOUT" eka-dev cat scripts/launch_fresh_vertex_owner.sh > "$launcher"
  /bin/sh "$launcher" owner-product
)
```

Open [the private browser](http://127.0.0.1:18971/) if it does not open automatically. Paste the access token from the Mac clipboard and sign in. Select **Employee Knowledge Assistant** for the GitLab public handbook or **Wix Customer Support** for the Wix help corpus. Grant processing consent for the selected corpus. Ask natural questions or repeat a question deliberately. The lease allows up to 20 query admissions and 40 provider starts over 120 minutes. Revoke consent in the browser and press Ctrl+C in the launcher Terminal to stop. If startup fails after registration, preserve the printed guest session path. The same checkout can resume that session with `/bin/sh "$launcher" resume "$session"` after saving the launcher again and setting `session` to that printed path. Its original expiry still applies.

The owner-only grant pins the exact Vertex generation version, the reviewed corpus provenance, the executable revision and runtime SHA-256 `a5cff52b9b3eeb43fb95bade6b1b93e22c04f6d307568f0a0010ac48ab7f17f7`. The launch reservation is $4.591424 against a $5 session cap, with $6 aggregate owner, $19 combined incremental and $25 cumulative ceilings. The $3 migration and $10 engineering caps remain enforced. [EAEP authorization](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7851875327)

## Verified live engineering outcome

| Case | Surface | Live outcome | Citation verification |
| --- | --- | --- | --- |
| B03 | GitLab browser | Answer with three citations on the earlier corrective build | Opened one in Chromium. Its outbound request is byte-identical on the final runtime. |
| C09 | Wix browser | Partial read-only checkout guidance with one citation on the final runtime | Opened the citation in Chromium. The browser did not claim to verify the customer's order. |
| C06 | GitLab HTTP v1 | Answer with three citations on the final runtime | Reopened all three through HTTP v1. |
| C10 | Wix HTTP v1 | Answer with three citations on the final runtime | Reopened all three through HTTP v1. |

The affected Wix browser case ran from candidate `133583dbf9daf2a1c7041a2c53cf1692547d3915`. The API verification ran from `58657655c1c0ed722f0080edb803a5cb2de651c9`. Both used the same application runtime digest `cfc90afce31a463d22fa909a9b6ceed3780dd4f88bf9a947d1e4d143a4f9bd29`. Startup used the existing renewable binding, private Mac relay for the browser and guest loopback for the API. This is successful live engineering QA. Owner product acceptance and formal A-05 remain open.

All 22 engineering starts settled without new unresolved holds. QA stopped after the two final API citation checks. No owner session was created or reopened.

## Wix browser guidance follow-up

Live candidate `5e8a1eb7c7d01fe4d847dc51df775bbee5c3ac7f` answered B03 in Chromium and C06 and C10 through HTTP v1. A B03 citation and all six API citations reopened. C09 safely abstained with one vetted checkout-verification option. The targeted correction directs Vertex to select vetted verification guidance and constrains the output to a partial answer with an empty provider message. The existing server supplies the order-status notice. The focused offline browser check passed with the migrated Wix index and reopened its citation. The actual private browser then returned partial guidance and reopened the citation. The other three successful requests reconstruct byte-for-byte on the final runtime. General browser and API response schemas remain unchanged.

Use the saved-file launcher procedure with `EKA_ACTIVATION_CHECKOUT=/tmp/eka-vertex-integration-guidance` and mode `engineering-guidance`. The distinct scope admits only C09, at most two starts and $0.229571200. It requires both prior eight-start engineering tranches to have settled and shares the original four-hour clock. No prior attempt or owner scope is reset.

## B03 live integration recovery

The second live B03 attempt settled the embedding and generation normally. The generation's local record says `check_stage=passed` with the expected model version. The LlamaIndex trace contains the authorized, rendered eight-passage frame and both wire starts, with no verified result. This places the 502 after structured transport decoding and before verified response delivery. The retained evidence does not identify the rejected draft field. The first attempt's version-configuration failure is separate.

A read-only reconstruction matched the exact 10,671-byte live request digest. The request schema permitted arbitrary strings where local validation strictly bounds claim and message fields. Six offered passages exceeded the local claim length, so a provider-selected multi-sentence quote could satisfy the old wire schema and still be rejected by EKA. The prior end-to-end test used a Wix question, historical Developer API indexes, and an in-process draft maker that deliberately emitted already-valid quotes. It exercised model-version continuity and omitted the live response-contract boundary that B03 exposed.

The new Vertex wire enumerates offered evidence IDs and describes local claim and message limits using supported schema fields. The known B03 frame now fits at 11,450 of 12,288 bytes. Strict schema, authoritative identifiers, ACLs, applicability, grounding, source revalidation, deadlines and accounting still govern admission and publication. The request trace adds server-selected failure stages and allowlisted schema rule codes, without storing any response fields or validation input. Citation revalidation exposes a safe stage event. The application still rejects an invalid draft.

Four targeted application-path checks used the real migrated Vertex indexes and synthetic Vertex-shaped replies for B03. They verified the complete browser response and citation reopen, withholding an ungrounded draft, stage and rule tracing for an oversized quote, and rejection of a non-STOP provider reply. They exercise the live-shaped pipeline offline. They do not establish provider compliance with the new schema, actual live response quality or customer acceptance.

### Launch from a saved Mac file

The owner reported that the saved-file path launched while the piped form did not. Use a local file for the shell program so its stdin is available to the command rather than carrying its own source. For an active, matching grant, set `EKA_ACTIVATION_CHECKOUT` and `EKA_REGISTERED_SESSION` to its exact installed checkout and registered directory, then run:

```sh
(
  set -eu
  launcher=$(mktemp /private/tmp/eka-launcher.XXXXXXXX)
  trap 'rm -f "$launcher"' EXIT
  sbx exec -w "$EKA_ACTIVATION_CHECKOUT" eka-dev cat scripts/launch_fresh_vertex_owner.sh > "$launcher"
  export EKA_ACTIVATION_CHECKOUT
  /bin/sh "$launcher" resume "$EKA_REGISTERED_SESSION"
)
```

Keep the two historical owner grants and attempts intact. The corrected integration build is installed separately at `/tmp/eka-vertex-integration-recovery`. An earlier runtime's grant cannot start this build. The existing renewable credential binding is available through the Mac injection route.

### Live engineering outcome and corrective tranche

The first engineering tranche verified operational startup through the real Mac relay and exercised both live surfaces. B03, C09, C06 and C10 all returned HTTP 200 and safe abstentions at grounding. All eight provider starts settled and the worker was shut down. No successful live answer or customer semantic acceptance was established.

The next Vertex path provides the model with numbered support options drawn from the exact LlamaIndex passages. The server prechecks source wording, scope and relevance and validates the selected numbers before running the existing grounding and citation publication checks. This removes the need for the provider to reproduce or paraphrase quote text while retaining LlamaIndex-owned synthesis and local response integrity. Seven focused offline checks passed. All four reconstructed live frames fit under the existing byte cap.

Use the saved Mac file procedure below with checkout `/tmp/eka-vertex-integration-followup` and launch mode `engineering-followup` when QA resumes. The launcher binds a new reference under the same consolidated authority and checks the first engineering grant's original clock and settlements. This corrective tranche has eight starts and at most $0.918284800. It does not reopen the owner leases.

### Authorized engineering QA

[EAEP amendment 7849175743](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7849175743) authorizes up to $10, 200 engineering starts and four hours, with a $20 shared ceiling. The initial tranche keeps the current $10 runtime aggregate guard. It admits the four approved question and surface pairs, at most eight starts and $0.918284800. Read-only reconciliation included the settled migration, both failed B03 pairs and retained holds. The new reference preserves old owner and migration records and pins the known generation version. The grant remains active for a maximum of one hour. Stop on the first material failure and preserve the evidence. No per-question authorization, retries, provider fallback or new transmission scope.

The Mac has the renewable binding. Start the engineering app once from a saved local launcher. This preflights the application and private Mac relay and does not ask a question:

```sh
(
  set -eu
  export EKA_ACTIVATION_CHECKOUT=/tmp/eka-vertex-integration-recovery
  launcher=$(mktemp /private/tmp/eka-engineering.XXXXXXXX)
  trap 'rm -f "$launcher"' EXIT
  sbx exec -w "$EKA_ACTIVATION_CHECKOUT" eka-dev cat scripts/launch_fresh_vertex_owner.sh > "$launcher"
  /bin/sh "$launcher" engineering
)
```

The engineering controller keeps one authenticated application worker at a time. Codex verifies the browser and its citations, requests only the two permitted bearer surface transitions, then stops the worker. The engineering grant is separate from product acceptance.

## Resume the registered owner session

Resume the existing registered session with the installed launcher overlay. The existing grant pins executable `cb912ca3f0f0e108b04acd575baa0fd3643e36e5` and runtime `cca9f9ee10201005eb80acedc08ea9d3da1f12e052cf1444dd2d8e9c9fadd840`. Resume preserves both, and does not register a grant or reset the window.

```sh
launcher=$(mktemp /private/tmp/eka-launcher.XXXXXXXX)
sbx exec -w /tmp/eka-vertex-fresh-7848030405 eka-dev cat scripts/launch_fresh_vertex_owner.sh > "$launcher" &&
  /bin/sh "$launcher" resume "$EKA_REGISTERED_SESSION"
rm -f "$launcher"
```

Both previous Mac invocations exited before the Chrome call. Their exit branch discarded the readiness error and left no guest or relay logs, so the triggering historical error is unavailable. The previous guest guard also gave the application only five seconds to bind, and the Mac launched both workers concurrently. The corrected launcher keeps the guest command in the foreground, keeps stdin independent of the piped script, waits for the guest's own PID and application readiness before starting its Unix socket and the Mac relay, and retains private stage logs and exit statuses on failure. Chrome opens only after the Mac relay returns the live application's readiness response.

The real EKA offline process and private Unix/TCP relay returned HTTP 200 for readiness and the UI in isolated loopbacks. The Mac credential binding and Chrome invocation remain host-side. The registered lease had zero local queries and zero attempts when inspected. No grant, provider call, index or historical row was changed.

## Fresh owner session after the B03 decoder correction

[EAEP decision 7848030405](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7848030405) authorizes the corrected candidate and a fresh eight-attempt owner session. The original B03 request and two HTTP 200 provider starts remain immutable. The original $0.004033700 settlement and proposed $0.918284800 reservation total $0.922318500, leaving $0.077681500 under the original $1 owner cap. The new reference is separate and capped at $0.995966300. Combined owner starts are limited to the original two plus the eight fresh starts. The new scope pins the version observed on B03, `gemini-3.1-flash-lite`.

The correction gives the structured decoder the version of the exact response already validated and committed by the deferred Vertex wire. Fixed-version scopes retain their exact check. Three end-to-end checks passed without egress or provider calls. They covered a deferred browser reply and citation reopen, bearer worker restart with the same version, a fixed-version grant, and rejection of a changed version. No application or paid request was started for verification.

The completed release remains at `var/corrective-vertex-7832543330` with 4,147 vectors and manifest SHA-256 `f70ba90a371dd2454be7e21c49b385891b8095fdc483e1cb38c9ea3e59fe2a27`. The original licensed release, both index hashes and the original owner settlement passed read-only checks. Ledger-accounted spend was $3.039260150 including $2.361423925 in retained holds before the fresh reservation. Corrected runtime SHA-256 `cca9f9ee10201005eb80acedc08ea9d3da1f12e052cf1444dd2d8e9c9fadd840`.

When ready to participate, run this from Mac Terminal with the existing `eka-dev` connection. The launcher prepares and registers the new fixed 60-minute scope, injects the existing renewable handle, opens the private browser through the existing relay, and copies the local sign-in token. Its readiness request is non-billable. Paste the token to sign in. Grant consent per profile and manually submit only the approved browser questions in the table below. The application issues no paid request until the owner submits a question.

```sh
launcher=$(mktemp /private/tmp/eka-launcher.XXXXXXXX)
sbx exec -w /tmp/eka-vertex-fresh-7848030405 eka-dev cat scripts/launch_fresh_vertex_owner.sh > "$launcher" &&
  /bin/sh "$launcher"
rm -f "$launcher"
```

Stop with Ctrl-C after revoking browser consent. The launcher prints the fresh guest session directory. To resume within the same lease or switch to the approved local bearer client, stop the current worker and pass `resume "$SESSION"` or `bearer "$SESSION" "$PROFILE"` to the same launcher as arguments to `/bin/sh "$launcher"`. The bearer request example and the exact four assignments below apply to the fresh grant. If port 18971 still belongs to the previous Mac relay, stop that prior launcher first. A-05 remains required before formal semantic acceptance and release.

## Original activation procedure and evidence

The owner authorized this relay correction and local licensing completion as an increment on `9f8d397b9c043ef764cbe3ae9a75adbfe520beff`. The detached staging checkout leaves the migration's worktree and loaded executable intact. The previously verified Mac bridge used an owner-only guest Unix socket and a Mac loopback proxy. The new relay admits the exact browser routes for sign-in, consent, queries, citations and licensing. It forwards the session cookie, profile, processing scope and bounded JSON to the existing app. It leaves provider credentials with the application. There is no sandbox port publish, network-policy update, new dependency, fallback or retry. The framework keeps its existing loopback, authorization and deadline guards.

Activation awaits the completed migration and its final worker digest, final index verification and the reconciled ledger. [EAEP’s final activation contract](https://github.com/jonnohuang/enterprise-ai-engineering-portfolio/issues/1#issuecomment-7834448862) permits the first authorized response from the pinned `gemini-3.1-flash-lite` endpoint on `aiplatform.us.rep.googleapis.com` at `us` to bind the literal `modelVersion`. A null version in the exact pinned Vertex scope enables this path. The first linked generation must commit its valid version and settlement before exposing the reply or admitting another generation. Every later generation uses that exact version across browser and bearer workers. A missing, malformed, unrelated or changed version rejects the reply and fences subsequent generation. A-05 is deferred for this exploratory session and is required before formal semantic acceptance or release.

## Reservation and identity

The Cloud-reported [Standard PayGo rates](https://cloud.google.com/model-garden/pricing) are 300 nano-USD per embedding input token, 275 per generation input token and 1,650 per generation output token including reasoning. Each stage reserves at most 12,288 wire bytes plus 256 tokens. Generation reserves 65,536 billed output tokens plus 800 visible tokens. Four complete pairs at those rates reserve `4 × (12,544 × (300 + 275) + 66,336 × 1,650) = 466,668,800 nano-USD`, or **$0.466668800**. The Vertex grant schema enforces minimum reservations of 300, 550 and 3,300 nano-USD per token, including the two-times margin on generation. The owner grant uses those exact rates. This reserves **$0.918284800**, with $0.081715200 remaining against $1. The register command requires all 4,147 migration attempts started, completed and settled within the $3 migration cap. It adds the full owner reserve to shared accounted spend, including retained holds, when checking the $10 cumulative cap. It does not reset the migration lease or charge or reserve a provider attempt.

The application runtime digest is `3eb10d1fadfd13ed58c81d53f66adae05a89222f59bc4cdda5b034d5930556be`. The profile lock is `3991647704d91384263483d9095369a2beb46d1f88cfd057df2807c16eb9437b`. The profile revision is `vertex-us-central1-7832543330`, with `gemini-embedding-001` in `us-central1`, 768 dimensions, in project `gen-lang-client-0921835702`. Both provider requests remain Vertex-only. The exact embedding version is copied from the completed worker manifest, including JSON `null` if omitted by the publisher.

## After the completed migration

Run from Mac Terminal. Set `CANDIDATE` to the published candidate SHA and `WORKER_PROVENANCE_SHA256` to the digest printed with the worker's final `vertex_release`. Use an owner-present window. The app checks the lease at startup, so schedule the start only after the browser relay and terminal are ready. The app comes up at the scheduled UTC epoch and registration never opens the application listener.

```sh
: "${CANDIDATE:?Set the published candidate SHA}"
: "${WORKER_PROVENANCE_SHA256:?Set the final completed worker digest}"
STAGE=/tmp/eka-vertex-activation-stage-9f8d397
ACTIVATION="$(sbx exec eka-dev mktemp -d /tmp/eka-vertex-activation.XXXXXXXX)"
sbx exec -w "$STAGE" eka-dev git worktree add --detach "$ACTIVATION" "$CANDIDATE"
guest() { sbx exec -w "$ACTIVATION" eka-dev "$@"; }
PY=/tmp/eka-b-compat.UJ6Vvh/native-venv/bin/python
ORIGINAL=/Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-vertex-7832543330
MANIFEST="$(guest env "PYTHONPATH=$ACTIVATION" "$PY" -P -B \
  scripts/complete_vertex_license.py "$ORIGINAL" "$WORKER_PROVENANCE_SHA256")"
INDEXES="$(printf '%s' "$MANIFEST" | python3 -c 'import json,sys; print(json.load(sys.stdin)["activation_indexes"])')"
PROVENANCE="$(printf '%s' "$MANIFEST" | python3 -c 'import json,sys; print(json.load(sys.stdin)["activation_provenance_sha256"])')"

GUEST_SESSION="$(guest mktemp -d /tmp/eka-vertex-owner.XXXXXXXX)"
SCOPE="$GUEST_SESSION/scope.json"
ADMISSION="$GUEST_SESSION/admission"
MAC_SESSION="$(mktemp -d /private/tmp/eka-vertex-owner.XXXXXXXX)"
guest cat scripts/vertex_owner_relay.py > "$MAC_SESSION/relay.py"
printf 'Mac relay: %s/relay.py\nGuest socket: %s/ui.sock\n' "$MAC_SESSION" "$GUEST_SESSION"
```

Verify the printed manifest before continuing. The utility validates the worker digest, both index hashes and counts of 3,677 and 470. It uses the original complete release if current. For a pre-licensing release it creates a private sibling activation copy containing the original provenance bytes, the unchanged indexes and a new notices-bound manifest. The JSON response identifies the activation directory, digest, both unchanged index hashes and embedding version.

In the same Mac Terminal, use the existing renewable mechanism to draft scope bytes. This operation and the approval-file pin edit affect only isolated activation artifacts. The registration step is explicit and checks the final runtime, migration accounting and both exact pins.

```sh
# Choose the start only when the owner and both terminals are ready.
START_AT=$(( $(date +%s) + 120 ))
VERTEX_HANDLE="$(sbx secret ls --sandbox eka-dev --env-name EKA_VERTEX_ACCESS_TOKEN --quiet)"
test -n "$VERTEX_HANDLE"
sbx exec -w "$ACTIVATION" --env "EKA_VERTEX_ACCESS_TOKEN=$VERTEX_HANDLE" eka-dev \
  env "PYTHONPATH=$ACTIVATION" "$PY" -P -B scripts/prepare_vertex_owner_activation.py \
  "$INDEXES" "$PROVENANCE" "$SCOPE" draft "$ADMISSION" "$START_AT"
unset VERTEX_HANDLE
sbx exec -i -w "$ACTIVATION" eka-dev "$PY" -P -B - "$SCOPE" "$PROVENANCE" <<'PY'
import sys
from hashlib import sha256
from pathlib import Path

scope = Path(sys.argv[1])
provenance = sys.argv[2]
path = Path("src/eka/framework_live_authorization.py")
raw = path.read_text()
for name, value in (
    ("APPROVED_VERTEX_SCOPE_SHA256", sha256(scope.read_bytes()).hexdigest()),
    ("APPROVED_VERTEX_PROVENANCE_SHA256", provenance),
):
    original = f"{name} = None"
    if raw.count(original) != 1:
        raise SystemExit(f"Expected an unset {name} in the isolated activation copy")
    raw = raw.replace(original, f'{name} = "{value}"')
path.write_text(raw)
PY
guest env "PYTHONPATH=$ACTIVATION" "$PY" -P -B scripts/prepare_vertex_owner_activation.py \
  "$INDEXES" "$PROVENANCE" "$SCOPE" register
```

The draft uses first-authorized-response binding. If authoritative evidence already establishes an exact version, set it at draft time with `--model-version`. Registration checks the historical accounting, records the exact `CampaignBudget.binding` and scope hash in the existing shared ledger, and prepares a separate owner-only admission database with the same digest and timestamps. The provider grant remains exclusive. If preparation fails, preserve all records and stop. A registered lease is fixed at its prepared start and expires after 3,600 seconds. Keep the same state and timestamps across all surfaces.

## Launch, access and stop

Check that the historical sign-in-only relay is no longer the Mac listener.
Use `lsof -nP -iTCP:18971 -sTCP:LISTEN` and, only if it identifies the
old EKA relay, stop it using `sh /private/tmp/eka-owner-access.KYxkIway/stop.sh`.
Use the following function in the Mac Terminal that already has the variables above. It uses the current renewable handle at each application launch. The guest uses the exact locked native Python. Browser mode opens only the restricted guest socket and loopback app. Bearer mode keeps only app loopback and is accessed via the already authorized local `sbx exec` client.

```sh
launch_owner() (
  set -eu
  handle="$(sbx secret ls --sandbox eka-dev --env-name EKA_VERTEX_ACCESS_TOKEN --quiet)"
  test -n "$handle"
  sbx exec -w "$ACTIVATION" --env "EKA_VERTEX_ACCESS_TOKEN=$handle" eka-dev \
    sh scripts/vertex_owner_guest.sh "$GUEST_SESSION" "$ADMISSION" "$SCOPE" "$INDEXES" "$@"
)
while [ "$(date +%s)" -lt "$START_AT" ]; do sleep 1; done
launch_owner
```

In a second Mac Terminal, set `MAC_SESSION` and `GUEST_SESSION` to the two printed directories. Run the relay in the foreground. In another tab, copy the current private browser token and open Chrome:

```sh
python3 "$MAC_SESSION/relay.py" "$GUEST_SESSION/ui.sock"
# In another Mac tab with GUEST_SESSION set:
sbx exec eka-dev cat "$GUEST_SESSION/access" | pbcopy
open -a "Google Chrome" http://127.0.0.1:18971/
```

Sign in and grant processing separately for each profile. Ask only the two browser questions. Reopen citations and use **About and licenses** to inspect source notices. Revoke consent before shutting down the browser. Clear the clipboard after sign-in if it still contains the token. Stop the Mac relay and the guest launch with Ctrl-C in their foreground terminals. If the guest supervisor remains after interruption, target only its recorded owner session:

```sh
sbx exec -i eka-dev python3 -B - "$GUEST_SESSION" <<'PY'
import os
import signal
import sys
from pathlib import Path

state = Path(sys.argv[1])
pid_file = state / "worker"
if pid_file.is_file():
    pid = int(pid_file.read_text())
    process = Path(f"/proc/{pid}")
    if process.exists():
        args = (process / "cmdline").read_bytes().split(b"\0")
        if b"scripts/vertex_owner_guest.sh" in args and os.fsencode(state) in args:
            os.kill(pid, signal.SIGTERM)
        else:
            raise SystemExit("Recorded PID does not identify the owner guest supervisor")
PY
```

| Surface | Profile | Exact approved question |
| --- | --- | --- |
| Browser | `employee-knowledge` | I'm expecting a baby. What leave benefits are available to US employees, and how do I apply? |
| Browser | `wix-support` | Has free shipping been applied to my order? |
| Bearer | `employee-knowledge` | What does GitLab sell? |
| Bearer | `wix-support` | What is Wix? |

After stopping the browser app and relay, use `launch_owner employee-knowledge` and then `launch_owner wix-support` in separate attended invocations with the same scope, admission state and lease. Stop each guest invocation before switching profiles. For each bearer launch, run the following once from a second Terminal with the same `GUEST_SESSION`. Select the corresponding profile and exact question from the table. This sends one authorized owner question and is reserved for the active human-testing lease:

```sh
sbx exec -i eka-dev python3 -B - "$GUEST_SESSION" "$PROFILE" "$QUESTION" <<'PY'
import json
import subprocess
import sys
from pathlib import Path

session, profile, question = sys.argv[1:]
token = (Path(session) / "access").read_text()
headers = f"Authorization: Bearer {token}\nX-EKA-Profile: {profile}\n"
subprocess.run(
    ["curl", "-q", "--noproxy", "*", "-fsS", "--max-time", "18", "-H", "@-",
     "-H", "Content-Type: application/json", "--data-binary", json.dumps({"question": question}),
     "http://127.0.0.1:18971/v1/query"],
    input=headers, text=True, check=True,
)
PY
```

Stop on lease expiry, unknown charge, timeout, quota, model or version mismatch, unauthorized material, or a material grounding or citation failure. Preserve the first attempts and shared ledger. The application continues to reject any repeat of an admitted question.

## Focused offline evidence

The eleven prior focused synthetic checks remain recorded. Six additional focused checks passed for the new contract, covering exact version persistence with spend settlement before answer return, later worker consistency, unfinished first generation fencing, missing/malformed/unacceptable versions, mismatch rejection, exact pre-pinning and revised rate arithmetic. They exercised browser bootstrap, access constraints, consent and query forwarding, header and body handling, both licensing paths, provenance mismatch, registration with a completed disposable ledger and historical hold preservation, and reservation arithmetic. The final increment verified all three scope rate floors and the four-question arithmetic in four focused checks. Ruff lint and formatting, shell syntax and Git whitespace checks passed. No live listener, official migration output, admission lease, paid ledger write or provider call ran during preparation.

A read-only ledger snapshot during preparation showed 703 migration reservations, 703 starts and 703 completed vectors, with $0.023193000 accounted for migration. Shared accounted spend was $2.904908550 including $2.361423925 in retained holds. All eight owner attempts were unused. Use final ledger values during registration.
