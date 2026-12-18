#!/bin/sh
# Run from the pinned activation checkout in eka-dev after the owner lease is registered.
set -eu

if [ "${SANDBOX_NAME:-}" != eka-dev ]; then
    printf '%s\n' "Run the owner guest inside eka-dev." >&2
    exit 1
fi
: "${EKA_VERTEX_ACCESS_TOKEN:?Missing the existing renewable sandbox binding}"
[ "$#" -ge 4 ] && [ "$#" -le 5 ]
session_dir=$1
admission=$2
scope=$3
indexes=$4
profile=${5:-}
python=/tmp/eka-b-compat.UJ6Vvh/native-venv/bin/python
release=/Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-r3

export PYTHONPATH="$PWD" EKA_PROVIDER=offline
"$python" -P -B - "$session_dir" <<'PY'
import os
import re
import stat
import sys
from pathlib import Path

path = Path(sys.argv[1])
info = path.lstat()
if (
    not re.fullmatch(r"/tmp/eka-vertex-owner\.[A-Za-z0-9]{8}", str(path))
    or not stat.S_ISDIR(info.st_mode)
    or stat.S_IMODE(info.st_mode) != 0o700
    or info.st_uid != os.getuid()
    or any(os.path.lexists(path / name) for name in ("access", "ui.sock", "worker"))
):
    raise SystemExit("Use a fresh private owner session directory")
PY
listeners=$(ss -H -ltn 'sport = :18971') || {
    printf '%s\n' "Could not inspect the guest owner port." >&2
    exit 1
}
if [ -n "$listeners" ]; then
    printf '%s\n' "The owner port is already in use" >&2
    exit 1
fi
umask 077
EKA_DEMO_TOKEN=$("$python" -B -c 'import secrets; print(secrets.token_urlsafe(42))')
printf '%s' "$EKA_DEMO_TOKEN" > "$session_dir/access"
printf '%s\n' "$$" > "$session_dir/worker"
export EKA_DEMO_TOKEN

app_pid=
socket_pid=
cleanup() {
    trap - EXIT
    if [ -n "$app_pid" ]; then kill "$app_pid" 2>/dev/null || :; fi
    if [ -n "$socket_pid" ]; then kill "$socket_pid" 2>/dev/null || :; fi
    if [ -n "$app_pid" ]; then wait "$app_pid" 2>/dev/null || :; fi
    if [ -n "$socket_pid" ]; then wait "$socket_pid" 2>/dev/null || :; fi
    rm -f "$session_dir/access" "$session_dir/ui.sock" "$session_dir/worker"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

set -- "$python" -P -B -m src.eka.demo serve --host 127.0.0.1 --port 18971 \
    --framework-recording-state "$admission" --framework-principal aster-operator \
    --framework-profiles "$release" --framework-gemini-indexes "$indexes" \
    --framework-vertex-scope "$scope"
if [ -n "$profile" ]; then
    case "$profile" in employee-knowledge|wix-support) ;; *) exit 2 ;; esac
    set -- "$@" --framework-surface bearer --framework-bearer-profile "$profile"
else
    set -- "$@" --framework-surface browser
fi
# Uvicorn receives SIGTERM in cleanup to finish its normal shutdown.
"$@" &
app_pid=$!
unset EKA_VERTEX_ACCESS_TOKEN EKA_DEMO_TOKEN
if ! "$python" -P -B scripts/wait_vertex_owner_ready.py "$app_pid"; then
    if ! kill -0 "$app_pid" 2>/dev/null; then
        app_status=0
        wait "$app_pid" || app_status=$?
        printf 'Guest application exited with status %s.\n' "$app_status" >&2
        app_pid=
    fi
    exit 1
fi
if [ -z "$profile" ]; then
    env -i PATH=/usr/bin:/bin /usr/bin/socat \
        "UNIX-LISTEN:$session_dir/ui.sock,mode=0600,fork" TCP4:127.0.0.1:18971 &
    socket_pid=$!
    attempts=0
    until [ -S "$session_dir/ui.sock" ]; do
        if ! kill -0 "$socket_pid" 2>/dev/null || [ "$attempts" -ge 40 ]; then
            printf '%s\n' "Guest Unix-socket relay did not start." >&2
            exit 1
        fi
        attempts=$((attempts + 1))
        sleep 0.25
    done
fi
printf '%s\n' "EKA guest loopback ready."
wait "$app_pid"
