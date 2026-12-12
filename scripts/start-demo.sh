#!/bin/sh
set -eu
. "$(dirname -- "$0")/demo-host.sh"

case "${1:-}" in
    --help|-h)
        printf '%s\n' 'Usage: start-demo.sh [--offline|--scale|--hosted] [--prepare-toolchain] [--port PORT]' \
            '       start-demo.sh --sandbox|--sandbox-portfolio' 'Offline is the default. Hosted uses Gemini.'
        exit 0
        ;;
    --sandbox|--sandbox-portfolio)
        [ "$#" -eq 1 ] || fail "Use start-demo.sh $1 without additional options."
        sandbox_mode=${1#--}
        ;;
    *)
        mode=offline
        case "${1:-}" in
            --hosted) mode=hosted; shift ;;
            --scale) mode=scale; shift ;;
            --offline) shift ;;
        esac
        if [ "${1:-}" = --prepare-toolchain ]; then
            eka_prepare_toolchain=yes
            shift
        fi
        port=$(local_guest start --mode "$mode" "$@") || exit 1
        case "$port" in ''|*[!0-9]*) fail "The launcher did not return a local port." ;; esac
        url="http://127.0.0.1:$port"
        show_demo
        exit 0
        ;;
esac
require_sandbox_cli

row=$(sandbox_row) || fail "Could not find the existing $sandbox sandbox. Open it in Docker Sandboxes and retry."
umask 077
mkdir -p "$host_state"
published=
if ! loopback_mapping "$row"; then
    if ! sbx port publish "$sandbox" "127.0.0.1:$port:$port"; then
        fail "Could not publish Mac localhost port $port. Release the conflicting port and retry."
    fi
    : > "$mapping"
    published=yes
fi

if ! guest start "$sandbox_mode" >/dev/null; then
    if [ "$published" = yes ] && sbx port unpublish "$sandbox" "127.0.0.1:$port:$port"; then
        rm -f "$mapping"
    fi
    fail "EKA could not start in $sandbox. See the sandbox message above."
fi
attempts=0
local_get() {
    curl --noproxy '*' --fail --silent --max-time 2 "$url$1"
}
until [ "$(local_get /healthz)" = '{"status":"alive"}' ] &&
      [ "$(local_get /readyz)" = '{"status":"ready"}' ] &&
      local_get / | grep -Fq '<title>EKA | Evidence Desk</title>'; do
    attempts=$((attempts + 1))
    [ "$attempts" -lt 8 ] || fail "Mac localhost could not reach EKA at $url. Check the mapping with: sbx port ls $sandbox"
    sleep 1
done
printf 'Verified EKA health, readiness and browser page through Mac localhost.\n'

show_demo
