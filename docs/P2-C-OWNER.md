# EKA P2-C owner acceptance

The published candidate supports Gemini Flash-Lite, Anthropic Haiku and
offline Qwen through the same structured generation interface. The public
knowledge profiles still use the local SQLite and FTS5 indexes. That
preserves stable source IDs and avoids an embedding authorization or another
index rebuild. The Gemini embedding implementation and prior indexes
remain available. Existing browser citations reopen through the signed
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

## Start the private browser

From Mac Terminal, enter the existing sandbox. In its shell, load
the generated `sbx-cs-` placeholder through the masked prompt.
The browser access token generated below is a separate, temporary token.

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
printf 'Paste the Docker placeholder (input hidden): '
IFS= read -r -s GEMINI_API_KEY
printf '\n'
export GEMINI_API_KEY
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
  --gemini-scope "$eka_owner_dir/gemini.json" --local-rag /tmp/eka-p2-b2-model-config.json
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
