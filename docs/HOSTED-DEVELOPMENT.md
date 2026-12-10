# EKA hosted development

The FastAPI demo uses the existing Free-tier Gemini project and completed
`gemini-embedding-001` index. EAEP standing authorization
`EAEP-2026-12-10-EKA-DEV-STANDING-R1` covers synthetic development. Keep
billing disabled and use the existing sandbox-provided `GEMINI_API_KEY`.
Use a single shared development state directory and start with one server
worker. The service listens on loopback.

```sh
export EKA_DATABASE="$HOME/.local/share/eka/eka23-campaign-r1/index.db"
export EKA_DEVELOPMENT_STATE="$HOME/.local/share/eka/eka23-development"
export EKA_PROVIDER=gemini-development
export EKA_GENERATION_MODEL=gemini-3.1-flash-lite
export EKA_MODE=demo EKA_DEMO_PRINCIPAL=aster-operator
EKA_DEMO_TOKEN=$(uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(32))')
export EKA_DEMO_TOKEN
uv run --locked python -m src.eka.demo serve
```

Open [the local demo](http://127.0.0.1:8000) and enter the runtime's demo
token. Select firmware `2.1`, ask “A badge came out wrong. What container
does it go in and what paperwork goes on it?”, and open the citation links.
Ask “Can I copy the front and back onto one badge in the same job?” with
the same firmware to see an abstention. The browser accepts exact
predefined synthetic development queries for the current principal and
firmware. Arbitrary text is rejected before provider dispatch. Evidence
links recheck access when opened. Other tenants' source routes return 404.

One embedding and one structured generation request normally handle a
query. Gemini selects evidence IDs, and EKA constructs the excerpts from
the authorized current index. Citation integrity is checked deterministically.
Semantic relevance and completeness are measured separately. Query limits
apply before dispatch, without remote token counting. Usage is reserved
in SQLite before each hosted request, including retries and metadata calls.
Rows store model, method, status, normalized outcome, timing, and reported
usage when available. The shared state allows one in-flight provider
operation, paces requests six seconds apart, and permits up to two
transient retries with exponential backoff and jitter inside the request
deadline. Repeated transient failures open a 60-second circuit.
Authentication and quota failures pause calls to the affected model for
five minutes and return distinct outcomes.

Use the same private state directory for every browser and evaluation run.
The development daily ceiling is 280 attempts per Pacific day, allowing
220 attempts for earlier project traffic on the transition day.
Set `EKA_DAILY_ATTEMPTS` lower if the project's remaining allowance or
provider quota is lower. Stop for persistent provider quota or
authentication errors, security incidents, or any indication of charges.
Gemini is the only external inference endpoint.

## Evaluation

Use the same shell configuration and run the evaluation commands from
the repository root. `probe` checks model availability in the current
project. A successful probe does not guarantee inference compatibility
or establish model quota.

```sh
uv run --locked python -m src.eka.evaluate_development probe
uv run --locked python -m src.eka.evaluate_development pilot
uv run --locked python -m src.eka.evaluate_development development
uv run --locked python -m src.eka.evaluate_development freeze
uv run --locked python -m src.eka.evaluate_development holdout
```

Compare pilots across candidate models with `EKA_GENERATION_MODEL`. Review
development results before freezing. The holdout validates the frozen
configuration, including the reported Gemini version. Each report keeps
case attempts, retains failures, and skips completed cases on resume.
The reports and usage database are separate from the historical campaign
and recovery records. If an experiment changes the application
configuration, preserve its prior report under a different filename and
keep the existing usage database.

To run the browser verification with Chrome and Node 24, use
`uv run --locked node scripts/hosted-browser.mjs` with
`EKA_PROVIDER=gemini-development`. Supply unused output paths in
`EKA_BROWSER_REPORT` and `EKA_BROWSER_SCREENSHOT` to collect evidence.
The script generates a disposable demo token and launches the normal
loopback app. The same command with the provider unset runs offline using
mocked Gemini.
