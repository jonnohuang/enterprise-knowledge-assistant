# Owner browser runbook

## Offline verification in the existing eka-dev sandbox

Use customer executable `691a4f0bc5b68cf23c3ae135464af1ea859e2462` and the existing verified `var/corrective-r3` releases. The recording continuation uses a single owner-only ledger. Its authorization expires at 2:34 p.m. PST on December 17, 2026, or at the applicable cumulative limit. Run steps that send a query only while the lease and engineering assignment are active. Opening or restarting the app preserves its counters and expiry. The closed assignment needs separate authority for another recording window.

The verified browser route is `python -m src.eka.demo serve` on loopback inside an isolated namespace. Use the existing headless Chromium driver when there is no browser GUI in that namespace. It generates a temporary local access token and exercises the same form, session, consent and evidence endpoints.

```bash
# Run from the customer worktree in eka-dev with the existing locked environment.
lease=/tmp/eka-framework-continuation-7816566185
tooling=/tmp/eka-b-compat.UJ6Vvh
release=/Users/jonathanhuang/Developer/portfolio/enterprise-knowledge-assistant/var/corrective-r3
test "$(date +%s)" -lt 1797546840
test -r "$lease/framework-pre-c-continuation/development-usage.sqlite3"
browser_home=$(mktemp -d "$lease/owner-browser-home.XXXXXX")
env -i PATH="$tooling/native-venv/bin:/usr/bin:/bin" HOME="$browser_home" \
  EKA_CHROME=/usr/bin/chromium EKA_PYTHON="$tooling/native-venv/bin/python" \
  EKA_BROWSER_MODE=framework-customer EKA_BROWSER_PORT=18967 \
  EKA_FRAMEWORK_RECORDING_STATE="$lease/framework-pre-c-continuation" \
  EKA_FRAMEWORK_PROFILES="$release" PYTHONDONTWRITEBYTECODE=1 \
  unshare --user --map-root-user --net python3 -I "$tooling/loopback.py" \
  node --experimental-websocket scripts/hosted-browser.mjs
```

For manual verification with a browser in the same namespace, launch the following with `EKA_DEMO_TOKEN` set to a temporary local sign-in token. Visit http://127.0.0.1:18967/ from that namespace and sign in with the same token. Keep the listener on loopback.

```bash
python -m src.eka.demo serve --host 127.0.0.1 --port 18967 \
  --framework-surface browser --framework-recording-state "$lease/framework-pre-c-continuation" \
  --framework-profiles "$release"
```

Grant processing for the selected profile, open a citation from a response, then switch profiles and grant processing again. Repeated requests in the same session and profile reuse consent while valid. Revocation stops subsequent recording and withholds in-flight responses. An authenticated session can still read authorized local evidence in its current profile. A stale or foreign citation is unavailable. The recorder uses 64-dimensional `eka-hashed-tokens` and synthesizes fixture replies. A partial answer is expected. Its output is for engineering verification.

Expiry or revoked consent denies processing. Insufficient quota returns HTTP 429. An elapsed request deadline returns HTTP 504 and retains a still-active worker until it exits. A processing or grounding problem can return an abstention or an unavailable response. Stop on a material failure or budget/lease expiry. Use the report and published traces for prior results.

## Proposed separately authorized live smoke

Request one explicit Gemini smoke for the existing private browser and one permitted bearer client. Limit it to four named public-development questions, one per surface and profile, at most eight provider calls and zero retries. Use `gemini-3.1-flash-lite` with `gemini-embedding-001`, 768 dimensions, the existing `customer-demo-r1` indexes and the exact profile revisions in the verification manifest. Preserve the 15-second request deadline, byte limit and per-stage limits. Set an owner-approved spend ceiling after reconciling current rates, billed-output limits and ledger headroom. A proposed USD 1 ceiling requires that verified worst-case reservation for all calls fits and the existing project has sufficient remaining headroom.

Before opening the live route, bind the exact separately approved scope and credential to a reviewed executable, the authorized profiles, the existing paid project ledger and a dedicated live admission window. Confirm the scope registration, rights, retention, provenance, credential isolation and outstanding historical holds. The offline build deliberately rejects `--framework-gemini-scope` before reading credentials or opening the paid ledger. A future approved launch selects both `--framework-gemini-indexes` and `--framework-gemini-scope` on the same private framework route. Browser consent must name Google Gemini and apply to the selected profile.

Verify actual stage admission, provider version and usage, reconciliation of reservations, useful cited answers and local citation reopening for both profiles. Stop on protocol/model mismatch, quota, expiry, unknown charge or any applicability, disclosure, grounding or citation violation. Live cancellation and settlement need their own evidence. This proposal excludes private cases and C scoring.
