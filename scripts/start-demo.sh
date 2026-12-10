#!/bin/sh
set -eu
. "$(dirname -- "$0")/demo-host.sh"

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

if ! token=$(guest start); then
    if [ "$published" = yes ] && sbx port unpublish "$sandbox" "127.0.0.1:$port:$port"; then
        rm -f "$mapping"
    fi
    fail "EKA could not start in $sandbox. See the sandbox message above."
fi
case "$token" in
    ''|*[!A-Za-z0-9_-]*) fail "The sandbox did not return a valid demo token." ;;
esac
[ "${#token}" -eq 43 ] || fail "The sandbox did not return a valid demo token."

attempts=0
local_get() {
    curl --noproxy '*' --fail --silent --max-time 2 "$url$1"
}
until [ "$(local_get /healthz)" = '{"status":"alive"}' ] &&
      [ "$(local_get /readyz)" = '{"status":"ready"}' ] &&
      local_get / | grep -q '<title>EKA Evidence Desk</title>'; do
    attempts=$((attempts + 1))
    [ "$attempts" -lt 8 ] || fail "Mac localhost could not reach EKA at $url. Check the mapping with: sbx port ls $sandbox"
    sleep 1
done
printf 'Verified EKA health, readiness and browser page through Mac localhost.\n'

printf 'Open %s and paste this demo access token:\n%s\n' "$url" "$token"
printf 'Select a sample question, then choose Ask EKA.\n'
open -a "Google Chrome" "$url" 2>/dev/null || open "$url" ||
    printf 'Open %s in your browser.\n' "$url"
