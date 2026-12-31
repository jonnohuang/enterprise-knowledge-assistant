#!/bin/sh
# Run on the Mac when the owner is ready. Use the existing renewable handle and private relay.
set -eu

activation=${EKA_ACTIVATION_CHECKOUT:-/tmp/eka-vertex-fresh-7848030405}
indexes=/Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-vertex-7832543330
provenance=f70ba90a371dd2454be7e21c49b385891b8095fdc483e1cb38c9ea3e59fe2a27
python=/tmp/eka-b-compat.UJ6Vvh/native-venv/bin/python
profile=
engineering=no
owner_product=no
grounded_owner=no
fail() { printf '%s\n' "$*" >&2; exit 1; }
for utility in sbx python3 curl lsof pbcopy open; do
    command -v "$utility" >/dev/null 2>&1 || fail "Required Mac command is unavailable: $utility"
done
guest() { sbx exec -w "$activation" eka-dev "$@"; }
bound_guest() {
    handle=$(sbx secret ls --sandbox eka-dev --env-name EKA_VERTEX_ACCESS_TOKEN --quiet) ||
        fail "The Mac could not resolve the existing Vertex binding."
    [ -n "$handle" ] || fail "The existing Vertex binding is absent."
    sbx exec -w "$activation" --env "EKA_VERTEX_ACCESS_TOKEN=$handle" eka-dev "$@"
}
stop_guest() {
    sbx exec -i eka-dev python3 -B - "$1" <<'PY'
import os
import signal
import sys
from pathlib import Path

state = Path(sys.argv[1])
worker = state / "worker"
if worker.is_file():
    proc = Path("/proc") / worker.read_text().strip()
    try:
        args = (proc / "cmdline").read_bytes().split(b"\0")
    except FileNotFoundError:
        pass
    else:
        if b"scripts/vertex_owner_guest.sh" not in args or os.fsencode(state) not in args:
            raise SystemExit("Owner PID does not name this guest supervisor")
        os.kill(int(proc.name), signal.SIGTERM)
PY
}

close_grounded_owner() {
    if ! guest test -d "$session/admission"; then
        return
    fi
    guest sh -ec '
        i=0
        while [ -e "$1/worker" ] || [ -e "$1/access" ] || [ -S "$1/ui.sock" ]; do
            [ "$i" -lt 120 ] || exit 1
            i=$((i + 1))
            sleep 0.25
        done
    ' sh "$session" &&
    guest env "PYTHONPATH=$activation" "$python" -P -B scripts/prepare_vertex_owner_activation.py \
        "$indexes" "$provenance" "$scope" archive-grounded
}

case "${1:-browser}" in
    functional-renewal)
        [ "$#" -eq 1 ]
        mode=$1
        engineering=yes
        : "${EKA_FUNCTIONAL_EXECUTABLE:?Supply the published functional candidate SHA}"
        : "${EKA_FUNCTIONAL_RUNTIME:?Supply the published functional runtime SHA-256}"
        [ "$activation" = "/tmp/eka-functional-renewal-$EKA_FUNCTIONAL_EXECUTABLE" ] ||
            fail "Use the exact staged renewal checkout."
        guest sh -ec 'listeners=$(ss -H -ltn "sport = :18971"); test -z "$listeners"' ||
            fail "The previous guest port is still occupied or could not be inspected."
        if lsof -nP -iTCP:18971 -sTCP:LISTEN >/dev/null 2>&1; then
            fail "The previous Mac relay port is still occupied."
        fi
        session=$(guest mktemp -d /tmp/eka-vertex-owner.XXXXXXXX)
        guest sh -ec 'umask 077; printf "%s\n" "$1" > .engineering-session' sh "$session"
        ;;
    browser|owner-product|owner-grounded|owner-reconfirmation|product-recovery|functional-qa|engineering|engineering-followup|engineering-guidance|engineering-api)
        [ "$#" -le 1 ]
        mode=${1:-browser}
        if [ "$mode" = owner-grounded ] || [ "$mode" = owner-reconfirmation ] || [ "$mode" = product-recovery ]; then
            grounded_owner=yes
            : "${EKA_OWNER_EXECUTABLE:?Supply the published grounded owner candidate SHA}"
            : "${EKA_OWNER_RUNTIME:?Supply the published grounded owner runtime SHA-256}"
            case "$mode:$activation" in
                owner-grounded:/tmp/eka-vertex-owner-grounded-8175583434|owner-reconfirmation:/tmp/eka-vertex-owner-reconfirmation-8197081489) ;;
                "product-recovery:/tmp/eka-product-recovery-$EKA_OWNER_EXECUTABLE") ;;
                *) fail "Use the exact staged grounded browser checkout." ;;
            esac
            guest sh -ec '
                test "$(git rev-parse HEAD)" = "$1"
                test -z "$(git status --porcelain)"
                listeners=$(ss -H -ltn "sport = :18971")
                test -z "$listeners"
                command -v timeout >/dev/null
            ' sh "$EKA_OWNER_EXECUTABLE" || fail "The grounded checkout or guest loopback differs."
            guest env "PYTHONPATH=$activation" "$python" -P -B -c '
import sys
from src.eka.framework_gemini import runtime_sha256
if runtime_sha256() != sys.argv[1]:
    raise SystemExit("The staged grounded owner runtime fingerprint changed.")
' "$EKA_OWNER_RUNTIME"
        elif [ "$mode" = owner-product ]; then
            owner_product=yes
            [ "$activation" = /tmp/eka-vertex-owner-product-7851875327 ] ||
                fail "Use the separately installed owner product candidate."
            guest sh -ec 'test -z "$(ss -H -ltn "sport = :18971")"' ||
                fail "The guest owner port is occupied or could not be inspected."
            guest env "PYTHONPATH=$activation" "$python" -P -B -c '
from src.eka.framework_gemini import runtime_sha256
if runtime_sha256() != "a5cff52b9b3eeb43fb95bade6b1b93e22c04f6d307568f0a0010ac48ab7f17f7":
    raise SystemExit("The installed owner application fingerprint changed.")
'
        elif [ "$mode" != browser ]; then
            engineering=yes
            case "$mode:$activation" in
                functional-qa:/tmp/eka-functional-delivery-7860027353|engineering:/tmp/eka-vertex-integration-recovery|engineering-followup:/tmp/eka-vertex-integration-followup|engineering-guidance:/tmp/eka-vertex-integration-guidance|engineering-api:/tmp/eka-vertex-integration-api-confirmation) ;;
                *) fail "Use the installed checkout for the requested engineering tranche." ;;
            esac
            guest sh -ec 'listeners=$(ss -H -ltn "sport = :18971"); test -z "$listeners"' ||
                fail "The previous guest application must be stopped before engineering QA."
            if [ "$mode" = functional-qa ]; then
                : "${EKA_FUNCTIONAL_EXECUTABLE:?Supply the published functional candidate SHA}"
                : "${EKA_FUNCTIONAL_RUNTIME:?Supply the published functional runtime SHA-256}"
                [ "$(guest git rev-parse HEAD)" = "$EKA_FUNCTIONAL_EXECUTABLE" ] ||
                    fail "The installed functional candidate commit changed."
                guest env "PYTHONPATH=$activation" "$python" -P -B -c '
import sys
from src.eka.framework_gemini import runtime_sha256
if runtime_sha256() != sys.argv[1]:
    raise SystemExit("The installed functional runtime fingerprint changed.")
' "$EKA_FUNCTIONAL_RUNTIME"
            fi
        fi
        if lsof -nP -iTCP:18971 -sTCP:LISTEN >/dev/null 2>&1; then
            printf '%s\n' "Mac port 18971 is occupied. Stop the existing EKA relay if identified." >&2
            exit 1
        fi
        if [ "$mode" = browser ]; then stop_guest /tmp/eka-vertex-owner.GGzX4sXS; fi
        session=$(guest mktemp -d /tmp/eka-vertex-owner.XXXXXXXX)
        scope=$session/scope.json
        start=$(( $(guest date +%s) + 25 ))
        if [ "$grounded_owner" = yes ]; then
            trap 'stop_guest "$session" || :; close_grounded_owner || :' EXIT
            trap 'exit 130' INT
            trap 'exit 143' TERM HUP
            if [ "$mode" = product-recovery ]; then
                printf 'Product recovery engineering directory %s\n' "$session"
            else
                printf 'Grounded owner activation directory %s\n' "$session"
            fi
            case "$mode" in
                owner-reconfirmation) tranche=--owner-reconfirmation ;;
                product-recovery) tranche=--product-recovery ;;
                *) tranche=--grounded-owner ;;
            esac
        elif [ "$owner_product" = yes ]; then
            printf 'Owner activation directory %s\n' "$session"
            tranche=--owner-product
        elif [ "$engineering" = yes ]; then
            tranche=--"$mode"
        else
            tranche=--fresh
        fi
        bound_guest env "PYTHONPATH=$activation" "$python" -P -B \
            scripts/prepare_vertex_owner_activation.py "$indexes" "$provenance" "$scope" \
            draft "$session/admission" "$start" "$tranche" --model-version gemini-3.1-flash-lite
        sbx exec -i -w "$activation" eka-dev "$python" -P -B - "$scope" "$provenance" <<'PY'
import sys
from hashlib import sha256
from pathlib import Path

name = Path("src/eka/framework_live_authorization.py")
text = name.read_text()
for key, value in (
    ("APPROVED_VERTEX_SCOPE_SHA256", sha256(Path(sys.argv[1]).read_bytes()).hexdigest()),
    ("APPROVED_VERTEX_PROVENANCE_SHA256", sys.argv[2]),
):
    before = f"{key} = None"
    if text.count(before) != 1:
        raise SystemExit("Expected an unused corrected activation checkout")
    text = text.replace(before, f'{key} = "{value}"')
name.write_text(text)
PY
        guest env "PYTHONPATH=$activation" "$python" -P -B \
            scripts/prepare_vertex_owner_activation.py "$indexes" "$provenance" "$scope" register
        if [ "$engineering" = yes ]; then
            guest sh -ec 'umask 077; printf "%s\n" "$1" > .engineering-session' sh "$session"
            printf 'Engineering session %s\n' "$session"
        elif [ "$mode" = product-recovery ]; then
            printf 'Engineering session %s\n' "$session"
        else
            printf 'Owner session %s\n' "$session"
            if [ "$owner_product" = yes ] || [ "$grounded_owner" = yes ]; then
                printf 'Owner lease expires at %s UTC.\n' "$(date -ur "$((start + 7200))" '+%Y-%m-%d %H:%M:%S')"
            fi
        fi
        while [ "$(guest date +%s)" -lt "$start" ]; do sleep 1; done
        ;;
    resume)
        [ "$#" -eq 2 ] || fail "Specify the registered guest session."
        if lsof -nP -iTCP:18971 -sTCP:LISTEN >/dev/null 2>&1; then
            fail "Mac port 18971 is already in use. Stop the old EKA relay before resuming."
        fi
        session=$2
        scope=$session/scope.json
        ;;
    bearer)
        [ "$#" -eq 3 ]
        session=$2
        scope=$session/scope.json
        profile=$3
        case "$profile" in employee-knowledge|wix-support) ;; *) exit 2 ;; esac
        ;;
    *) printf '%s\n' 'Use browser, owner-product, owner-grounded, owner-reconfirmation, functional-qa, functional-renewal, engineering, engineering-followup, engineering-guidance, engineering-api, resume SESSION or bearer SESSION PROFILE.' >&2; exit 2 ;;
esac

if [ "${mode:-}" = engineering-api ]; then
    bound_guest sh scripts/vertex_engineering_guest.sh "$session" "$session/admission" "$scope" "$indexes" "$((start + 3600))" employee-knowledge
    exit
fi
if [ -n "$profile" ]; then
    bound_guest sh scripts/vertex_owner_guest.sh "$session" "$session/admission" "$scope" "$indexes" "$profile"
    exit
fi
umask 077
mac_dir=$(mktemp -d /private/tmp/eka-vertex-fresh.XXXXXXXX)
guest cat scripts/vertex_owner_relay.py > "$mac_dir/relay.py" ||
    fail "Could not load the Mac relay from the installed activation checkout."
relay_manager=
keep_logs() {
    printf 'EKA startup diagnostics are in %s (guest.log, relay.log and probe.log).\n' "$mac_dir" >&2
}
cleanup() {
    trap - EXIT
    if [ -n "$relay_manager" ]; then
        kill "$relay_manager" 2>/dev/null || :
        wait "$relay_manager" 2>/dev/null || :
    fi
    stop_guest "$session" || :
    if [ "$grounded_owner" = yes ]; then
        close_grounded_owner || printf 'Fencing needs verification for %s.\n' "$session" >&2
    fi
}
manage_relay() {
    relay_pid=
    trap 'if [ -n "$relay_pid" ]; then kill "$relay_pid" 2>/dev/null || :; fi' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM HUP
    fail_relay() {
        keep_logs
        stop_guest "$session" || :
        fail "$1"
    }
    deadline=$(( $(date +%s) + 60 ))
    until grep -Fq 'EKA guest loopback ready.' "$mac_dir/guest.log"; do
        if [ "$(date +%s)" -ge "$deadline" ]; then
            fail_relay "Timed out waiting for the guest application and Unix socket."
        fi
        sleep 0.25
    done
    set -- "$session/ui.sock"
    if [ "${mode:-}" = product-recovery ]; then
        set -- "$@" --product-recovery
    fi
    python3 "$mac_dir/relay.py" "$@" </dev/null >"$mac_dir/relay.log" 2>&1 &
    relay_pid=$!
    deadline=$(( $(date +%s) + 20 ))
    until response=$(curl -q --noproxy '*' --max-time 10 -fsS http://127.0.0.1:18971/readyz 2>"$mac_dir/probe.log") &&
          [ "$response" = '{"status":"ready"}' ]; do
        if ! kill -0 "$relay_pid" 2>/dev/null; then
            relay_status=0
            wait "$relay_pid" || relay_status=$?
            relay_pid=
            fail_relay "Mac relay exited with status $relay_status before browser readiness."
        fi
        if [ "$(date +%s)" -ge "$deadline" ]; then
            fail_relay "The Mac relay could not reach the guest readiness endpoint."
        fi
        sleep 0.5
    done
    if [ "$engineering" = yes ] || [ "${mode:-}" = product-recovery ]; then
        : > "$mac_dir/browser-ready"
        printf '%s\n' "Private Mac relay verified. Codex can run the bounded engineering checks."
        wait "$relay_pid"
        fail_relay "The engineering Mac relay exited early."
    fi
    access=$(guest cat "$session/access") || fail_relay "The private sign-in token could not be read."
    [ -n "$access" ] || fail_relay "The private sign-in token is empty."
    printf '%s' "$access" | pbcopy || fail_relay "Could not copy the private sign-in token."
    unset access
    : > "$mac_dir/browser-ready"
    printf 'Ready at http://127.0.0.1:18971/ — paste the private access token to sign in.\n'
    if ! open -a "Google Chrome" http://127.0.0.1:18971/; then
        open http://127.0.0.1:18971/ || printf '%s\n' "Open the verified URL in a Mac browser." >&2
    fi
    relay_status=0
    wait "$relay_pid" || relay_status=$?
    relay_pid=
    fail_relay "Mac relay stopped with status $relay_status."
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
printf 'Starting registered EKA session %s.\n' "$session"
: > "$mac_dir/guest.log"
manage_relay &
relay_manager=$!
guest_status=0
# Keep sbx in the foreground and keep its stdin separate from the piped launcher.
if [ "${mode:-}" = functional-renewal ]; then
    bound_guest sh scripts/vertex_functional_guest.sh "$session" "$EKA_FUNCTIONAL_EXECUTABLE" \
        "$EKA_FUNCTIONAL_RUNTIME" "$indexes" </dev/null >"$mac_dir/guest.log" 2>&1 || guest_status=$?
elif [ "$engineering" = yes ]; then
    qa_expiry=$((start + 3600))
    if [ "$mode" = functional-qa ]; then
        qa_expiry=$(guest "$python" -P -B -c '
import json
import sys
with open(sys.argv[1], encoding="utf-8") as grant:
    print(json.load(grant)["expires_at"])
' "$scope") || fail "The registered campaign expiry could not be read."
    fi
    bound_guest sh scripts/vertex_engineering_guest.sh "$session" "$session/admission" "$scope" "$indexes" "$qa_expiry" \
        </dev/null >"$mac_dir/guest.log" 2>&1 || guest_status=$?
elif [ "$grounded_owner" = yes ]; then
    seconds=$((start + 7200 - $(guest date +%s)))
    [ "$seconds" -gt 0 ] || fail "The owner lease has expired."
    bound_guest timeout "$seconds" sh scripts/vertex_owner_guest.sh "$session" "$session/admission" "$scope" "$indexes" \
        </dev/null >"$mac_dir/guest.log" 2>&1 || guest_status=$?
    if [ "$guest_status" -eq 124 ]; then
        printf '%s\n' 'Owner lease expired.'
        guest_status=0
    fi
else
    bound_guest sh scripts/vertex_owner_guest.sh "$session" "$session/admission" "$scope" "$indexes" \
        </dev/null >"$mac_dir/guest.log" 2>&1 || guest_status=$?
fi
if [ "$guest_status" -ne 0 ] || [ ! -f "$mac_dir/browser-ready" ]; then
    keep_logs
    fail "Guest app supervisor exited with status $guest_status."
fi
