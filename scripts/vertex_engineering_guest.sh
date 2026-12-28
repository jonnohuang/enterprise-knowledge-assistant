#!/bin/sh
# Supervise the three approved surfaces under one bound engineering grant.
set -eu
[ "$#" -eq 5 ] || [ "$#" -eq 6 ]
session=$1
admission=$2
scope=$3
indexes=$4
expires=$5
profile=${6:-}
case "$profile" in ""|employee-knowledge|wix-support) ;; *) exit 2 ;; esac
worker=
stop_worker() {
    if [ -n "$worker" ]; then
        kill "$worker" 2>/dev/null || :
        wait "$worker" 2>/dev/null || :
        worker=
    fi
}
trap stop_worker EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
umask 077

while [ "$(date +%s)" -lt "$expires" ]; do
    if [ -z "$profile" ]; then
        sh scripts/vertex_owner_guest.sh "$session" "$admission" "$scope" "$indexes" &
    else
        sh scripts/vertex_owner_guest.sh "$session" "$admission" "$scope" "$indexes" "$profile" &
    fi
    worker=$!
    printf '%s\n' "${profile:-browser}" > "$session/engineering-surface"
    while [ ! -f "$session/engineering-next" ]; do
        if ! kill -0 "$worker" 2>/dev/null; then
            status=0
            wait "$worker" || status=$?
            worker=
            printf 'Engineering guest exited before a surface transition (status %s).\n' "$status" >&2
            exit 1
        fi
        [ "$(date +%s)" -lt "$expires" ] || exit 0
        sleep 0.25
    done
    next=$(cat "$session/engineering-next")
    rm -f "$session/engineering-next"
    stop_worker
    case "$profile:$next" in
        *:stop) exit 0 ;;
        :employee-knowledge|employee-knowledge:wix-support) profile=$next ;;
        *) printf '%s\n' "Invalid engineering surface transition." >&2; exit 1 ;;
    esac
done
