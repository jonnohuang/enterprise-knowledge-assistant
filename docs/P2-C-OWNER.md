# EKA P2-C owner acceptance

The published candidate supports Gemini Flash-Lite, Anthropic Haiku and
offline Qwen through the same structured generation interface. Gemini uses query-only semantic embedding against the two verified
existing SQLite indexes, with local FTS5 hybrid retrieval. No documents
are re-embedded. Qwen and Anthropic still use the local sparse and
hashed-token indexes. Existing browser citations reopen through the signed
session and selected profile. HTTP v1 remains deterministic.

## Conditional Gemini restoration

The original development ledger has $2.828551850 accounted, including
$2.357722225 unresolved, leaving $2.171448150 under the cumulative $5 cap.
The Gemini configuration retains that ledger and its advertised output
limit for conservative reservations. The published text rates for
`gemini-3.1-flash-lite` are $0.25 per million inputs and $1.50 per million
outputs including thinking. The ledger uses $0.50 and $3.00 planning
rates, retains uncertainty and does not retry. Anthropic accounting is
separate. [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite)

The owner authorized paid validation on the reinstated original project.
Google requires a positive prepaid balance for eligible Cloud credits on
Prepay. The specific reported credit eligibility is unverified. An API
billing rejection stops validation and is reported without additional
requests.
[Billing and eligible credits](https://aistudio.google.com/docs/billing#cloud-credits-prepay) · [Paid Services terms](https://aistudio.google.com/docs/terms#data-use-paid)

Use these owner steps only after authorizing the narrowly scoped
restoration. Run them in Mac Terminal. Review which rule owns the
existing Gemini deny. If it is organization-wide or global, stop here
rather than removing the global deny. An already existing sandbox allow
can be reused.

```sh
sbx policy ls eka-dev --wide
```

If the exact Gemini deny is scoped to `eka-dev`, remove that rule and allow
only the Gemini Developer API endpoint in `eka-dev`. Keep default deny
and any other restrictions in place.

```sh
sbx policy rm network --sandbox eka-dev --resource generativelanguage.googleapis.com
sbx policy allow network --sandbox eka-dev generativelanguage.googleapis.com
sbx policy ls eka-dev --wide
```

If the original project credential needs restoration, use its restricted
Generative Language API key at Docker's host-side prompt. Use the
`eka-dev` custom binding and `X-Goog-Api-Key` header. The proxy keeps the
real key on the host and displays a generated placeholder. Supply only
that placeholder to the sandbox process.

```sh
sbx secret set-custom --sandbox eka-dev \
  --host generativelanguage.googleapis.com --env GEMINI_API_KEY \
  --header X-Goog-Api-Key
```

[Docker Sandboxes custom secret documentation](https://docs.docker.com/ai/sandboxes/configuration/credentials/#custom-secrets)

## Persist the Docker placeholder once

Run this in Mac Terminal and enter the generated `sbx-cs-` placeholder,
never the API key. The value travels through standard input to the existing
sandbox only. The script preserves an existing assignment for manual review.

```bash
/bin/bash <<'MAC'
set -e
set +x
printf 'Docker Gemini placeholder (hidden): ' >&2
IFS= read -r -s eka_placeholder </dev/tty
printf '\n' >&2
[[ $eka_placeholder =~ ^sbx-cs-[A-Za-z0-9_-]{1,121}$ ]] ||
  { echo 'Expected the Docker-generated placeholder' >&2; exit 1; }
printf '%s\n' "$eka_placeholder" | sbx exec eka-dev /bin/bash -c '
  set -eu
  set +x
  IFS= read -r eka_placeholder
  [[ $eka_placeholder =~ ^sbx-cs-[A-Za-z0-9_-]{1,121}$ ]]
  eka_file=/etc/sandbox-persistent.sh
  [[ -f $eka_file && ! -L $eka_file && -w $eka_file ]]
  if grep -Eq "^[[:space:]]*(export[[:space:]]+)?GEMINI_API_KEY=" "$eka_file"; then
    echo "An assignment already exists. It was preserved." >&2
    exit 1
  fi
  printf "\nexport GEMINI_API_KEY=%s\n" "$eka_placeholder" >> "$eka_file"
'
unset eka_placeholder
sbx exec eka-dev /bin/bash -lc '
  [[ ${GEMINI_API_KEY:-} =~ ^sbx-cs-[A-Za-z0-9_-]{1,121}$ ]] &&
    echo "Scoped Docker placeholder available in a fresh shell."
'
MAC
```

Fresh Bash shells source the file automatically. Existing processes keep
their original environments. Start a new Codex process if it needs the
variable in its own environment. An existing Codex session can also start
a fresh login Bash child and launch the browser from that shell. No sandbox
restart is needed.

## Start the private browser

When the prepared owner listener is already running, proceed directly to
publishing its loopback mapping. To start a fresh listener later, enter
the existing sandbox from Mac Terminal.

```sh
sbx exec eka-dev bash -l
```

Inside `eka-dev` run:

```bash
set -e
cd /home/agent/.codex/worktrees/eka-4-p2-framework-rag/enterprise-knowledge-assistant
eka_python=/tmp/eka-p2-gates.5cesYN/venv/bin/python
eka_catalog=/Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-r3
test -x "$eka_python"
umask 077
eka_owner_dir=$(mktemp -d /tmp/eka-p2c-owner.XXXXXX)
"$eka_python" -B - "$eka_owner_dir" <<'PY'
import json
import os
import re
import sys
from pathlib import Path
from secrets import token_urlsafe
from time import time
from src.eka.ingest import digest
placeholder = os.environ["GEMINI_API_KEY"]
if not re.fullmatch(r"sbx-cs-[A-Za-z0-9_-]{1,121}", placeholder):
    raise SystemExit("Use only the generated Docker placeholder")
directory = Path(sys.argv[1])
(directory / "access").write_text(token_urlsafe(42))
(directory / "gemini.json").write_text(json.dumps({
    "approval": "eka-p2c-gemini-paid-public-and-synthetic-v1",
    "workspace": "eka-development-original",
    "terms": "gemini-paid-reviewed-public-and-synthetic",
    "profiles": ["employee-knowledge", "wix-support"],
    "expires_at": int(time()) + 4 * 3600,
    "max_attempts": 48,
    "credential_binding": digest(placeholder),
}))
PY
export EKA_DEMO_TOKEN="$(cat "$eka_owner_dir/access")"
printf 'Browser sign-in token: %s\n' "$EKA_DEMO_TOKEN"
eka_peer=$("$eka_python" -B -c 'from src.eka.demo_session import sandbox_forward_peer; print(sandbox_forward_peer())')
eka_host=$(ip -o -4 addr show dev eth0 scope global | awk 'NR==1 {split($4,a,"/"); print a[1]}')
"$eka_python" -B -m src.eka.demo serve --host "$eka_host" --forward-peer "$eka_peer" \
  --port 18805 --knowledge-profiles "$eka_catalog" \
  --gemini-scope "$eka_owner_dir/gemini.json" \
  --gemini-indexes /Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-hosted \
  --local-rag /tmp/eka-p2-b2-model-config.json
```

In a second Mac Terminal window, publish one loopback-only mapping. Remove
the previous EKA mapping on 18804 first if it is still active.

```sh
sbx port ls eka-dev
# If the prior EKA mapping is listed:
# sbx port unpublish eka-dev 127.0.0.1:18804:18804/tcp
sbx port publish eka-dev 127.0.0.1:18805:18805/tcp
lsof -nP -iTCP:18805 -sTCP:LISTEN
curl --noproxy '*' -fsS http://127.0.0.1:18805/readyz
open -a "Google Chrome" http://127.0.0.1:18805/
```

Confirm the Mac listener binds only to `127.0.0.1`. Sign in using the
temporary browser token. Choose Employee Knowledge Assistant or Wix
Customer Support, enable **Use Google Gemini for this question**, ask in
your own words and open an inline citation. The in-page source pane
should show provenance and a link to the original source. An unchecked
processing box uses Qwen with the approved local manifest.

For shutdown, remove the Mac mapping, stop the server with **Ctrl+C**,
then run `unset GEMINI_API_KEY EKA_DEMO_TOKEN` inside `eka-dev`. The
browser token expires and the historical ledgers remain available.

```sh
sbx port unpublish eka-dev 127.0.0.1:18805:18805/tcp
sbx port ls eka-dev
```

For an Anthropic session instead, retain the existing
`--anthropic-scope` and Anthropic disclosure. It uses the separate
Anthropic ledger. No automatic provider failover occurs, and the
deterministic or Qwen path can be selected without transmitting evidence.
