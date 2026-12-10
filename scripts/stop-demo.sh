#!/bin/sh
set -eu
. "$(dirname -- "$0")/demo-host.sh"

row=$(sandbox_row) || fail "Could not find the existing $sandbox sandbox."
guest stop || fail "EKA could not be stopped in $sandbox. See the sandbox message above."
if [ -f "$mapping" ]; then
    if loopback_mapping "$row"; then
        sbx port unpublish "$sandbox" "127.0.0.1:$port:$port" ||
            fail "EKA stopped. Remove the Quick Start mapping with: sbx port unpublish $sandbox 127.0.0.1:$port:$port"
    fi
    rm -f "$mapping"
fi
printf 'EKA demo stopped.\n'
