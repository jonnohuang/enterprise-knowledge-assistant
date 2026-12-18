#!/bin/sh
# Run on the Mac when the owner is ready. Use the existing renewable handle and private relay.
set -eu

activation=/tmp/eka-vertex-fresh-7848030405
indexes=/Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-vertex-7832543330
provenance=f70ba90a371dd2454be7e21c49b385891b8095fdc483e1cb38c9ea3e59fe2a27
python=/tmp/eka-b-compat.UJ6Vvh/native-venv/bin/python
profile=
guest() { sbx exec -w "$activation" eka-dev "$@"; }
bound_guest() {
    handle=$(sbx secret ls --sandbox eka-dev --env-name EKA_VERTEX_ACCESS_TOKEN --quiet)
    test -n "$handle"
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

case "${1:-browser}" in
    browser)
        [ "$#" -le 1 ]
        if lsof -nP -iTCP:18971 -sTCP:LISTEN >/dev/null 2>&1; then
            printf '%s\n' "Mac port 18971 is occupied. Stop the existing EKA relay if identified." >&2
            exit 1
        fi
        stop_guest /tmp/eka-vertex-owner.GGzX4sXS
        session=$(guest mktemp -d /tmp/eka-vertex-owner.XXXXXXXX)
        scope=$session/scope.json
        start=$(( $(guest date +%s) + 25 ))
        bound_guest env "PYTHONPATH=$activation" "$python" -P -B \
            scripts/prepare_vertex_owner_activation.py "$indexes" "$provenance" "$scope" \
            draft "$session/admission" "$start" --fresh --model-version gemini-3.1-flash-lite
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
        printf 'Owner session %s\n' "$session"
        while [ "$(guest date +%s)" -lt "$start" ]; do sleep 1; done
        ;;
    resume)
        [ "$#" -eq 2 ]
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
    *) printf '%s\n' 'Use browser, resume SESSION or bearer SESSION PROFILE.' >&2; exit 2 ;;
esac

if [ -n "$profile" ]; then
    bound_guest sh scripts/vertex_owner_guest.sh "$session" "$session/admission" "$scope" "$indexes" "$profile"
    exit
fi
mac_dir=$(mktemp -d /private/tmp/eka-vertex-fresh.XXXXXXXX)
guest cat scripts/vertex_owner_relay.py > "$mac_dir/relay.py"
app_job=
relay_job=
cleanup() {
    trap - EXIT
    if [ -n "$relay_job" ]; then kill "$relay_job" 2>/dev/null || :; fi
    if [ -n "$app_job" ]; then
        stop_guest "$session" || :
        kill "$app_job" 2>/dev/null || :
    fi
    rm -f "$mac_dir/relay.py"
    rmdir "$mac_dir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
bound_guest sh scripts/vertex_owner_guest.sh "$session" "$session/admission" "$scope" "$indexes" &
app_job=$!
python3 "$mac_dir/relay.py" "$session/ui.sock" &
relay_job=$!
checks=0
until curl -q --noproxy '*' --max-time 2 -fsS http://127.0.0.1:18971/readyz >/dev/null 2>&1; do
    kill -0 "$app_job" "$relay_job" 2>/dev/null && [ "$checks" -lt 20 ] || exit 1
    checks=$((checks + 1))
    sleep 0.5
done
guest cat "$session/access" | pbcopy
printf 'Ready at http://127.0.0.1:18971/ — paste the private access token to sign in.\n'
open -a "Google Chrome" http://127.0.0.1:18971/
wait "$app_job"
