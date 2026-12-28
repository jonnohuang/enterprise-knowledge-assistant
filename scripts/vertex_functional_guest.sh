#!/bin/sh
# Retain the existing Mac binding while stopping, fencing and switching exact QA runtimes.
set -eu
[ "$#" -eq 4 ]
[ "${SANDBOX_NAME:-}" = eka-dev ]
: "${EKA_VERTEX_ACCESS_TOKEN:?Missing the existing renewable sandbox binding}"
session=$1
executable=$2
fingerprint=$3
indexes=$4
python=/tmp/eka-b-compat.UJ6Vvh/native-venv/bin/python
controller=$PWD
worker=
grant=
expires=
umask 077

prepare() {
    PYTHONPATH="$PWD" "$python" -P -B scripts/prepare_vertex_functional_continuation.py "$session" "$@"
}

stop_worker() {
    if [ -n "$worker" ]; then
        kill -TERM "$worker" 2>/dev/null || :
        wait "$worker" 2>/dev/null || :
        worker=
    fi
    if [ -n "$grant" ]; then
        (cd "$controller" && prepare fence "$grant")
        rm -f "$session/active-grant"
        grant=
    fi
}
trap stop_worker EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

activate() {
    case "$1" in *[!a-f0-9]*|"") return 1 ;; esac
    case "$2" in *[!a-f0-9]*|"") return 1 ;; esac
    [ "${#1}" -eq 40 ] && [ "${#2}" -eq 64 ]
    cd "/tmp/eka-functional-renewal-$1"
    listeners=$(ss -H -ltn 'sport = :18971')
    if [ -n "$listeners" ] || [ -e "$session/active-grant" ] || [ -e "$session/worker" ] ||
       [ -e "$session/ui.sock" ] || [ -e "$session/access" ] || [ -e "$session/engineering-next" ]; then
        printf '%s\n' "Stop the previous private guest before registering the successor." >&2
        return 1
    fi
    prepare activate "$1" "$2"
    grant=$(cat "$session/active-grant")
    window=$("$python" -B -c '
import json
import sys
from pathlib import Path
scope = json.loads(Path(sys.argv[1]).read_text())
print(scope["starts_at"], scope["expires_at"], "wix-support" if scope["prompts"] else "")
' "$grant/scope.json")
    set -- $window
    start=$1
    expires=$2
    while [ "$(date +%s)" -lt "$start" ]; do sleep 0.25; done
    sh scripts/vertex_engineering_guest.sh "$session" "$grant/admission" "$grant/scope.json" "$indexes" "$expires" "${3:-}" &
    worker=$!
}

activate "$executable" "$fingerprint"
while [ "$(date +%s)" -lt "$expires" ]; do
    if [ -f "$session/campaign-next" ]; then
        IFS=' ' read -r action next_id next_fingerprint extra < "$session/campaign-next"
        rm "$session/campaign-next"
        [ -z "$extra" ]
        stop_worker
        case "$action" in
            pause) [ -z "$next_id$next_fingerprint" ] ;;
            stop) [ -z "$next_id$next_fingerprint" ]; exit 0 ;;
            revoke)
                [ -z "$next_id$next_fingerprint" ]
                (cd "$controller" && prepare revoke)
                exit 0
                ;;
            activate) activate "$next_id" "$next_fingerprint" ;;
            *) exit 2 ;;
        esac
    elif [ -n "$worker" ] && ! kill -0 "$worker" 2>/dev/null; then
        status=0
        wait "$worker" || status=$?
        worker=
        stop_worker
        printf 'Engineering guest stopped with status %s.\n' "$status" >&2
        exit "$status"
    fi
    sleep 0.25
done
