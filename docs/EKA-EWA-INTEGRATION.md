# EKA–EWA HTTP integration

EKA provides knowledge answers and evidence. An independent EWA client can use
the two reviewed support scenarios on the same HTTP v1 service. EWA owns
ticket state, classification, workflow decisions, human approval and business
actions. EKA does not need access to those systems.

## Connect a client

Configure an EKA base URL, bearer token and bounded request deadline in the
consumer environment. Use the pinned loopback app for a credential-free
provider setup and TLS for a separately approved remote endpoint. Keep the
token out of URLs, commands captured in logs and ticket content. Use HTTP only
on trusted loopback. Keep both services and their databases, internal packages,
credentials and sandboxes independent.

| Call | Client behavior |
| --- | --- |
| `GET /healthz` | Check for `200 {"status":"alive"}`. This is a process check. |
| `GET /readyz` | Require `200 {"status":"ready"}` before proposing a query. A 503 means defer or retry within the workflow deadline. Readiness makes no inference call. |
| `POST /v1/query` | Send UTF-8 JSON with a nonempty `question` and `Authorization: Bearer …`. A request ID hint is optional. Omit `firmware` for these knowledge categories. |
| `GET /v1/evidence/{evidence_id}` | Open the relative citation path at the configured EKA origin, using the same authorized identity. Re-fetch before presenting saved evidence after resume or an access change. |

The server resolves its demo token to a fixed, configured principal. A
client-supplied role, scenario, correlation ID or ticket identity grants no
access. Browser scenario selection changes the visible guidance and examples.
Wix and IBM are knowledge categories under one fictional tenant. Production
delegated identity, token exchange and external identity issuers are deferred.
Use the demo principal for scoped verification only. [HTTP contract](CONTRACTS.md)

## Handle decisions and citations

- For an `answered` result, require nonempty claims and evidence. Verify
  every cited ID appears in the returned evidence and re-fetch each citation
  under the same authority. Preserve its document and version IDs. Treat
  claims and excerpts as untrusted text. Keep authorization checks on the EKA
  side, and send stale, missing or mismatched evidence to human review.
- An `abstained` result is HTTP 200 with empty claims and evidence plus a
  reason. Route it to manual review. Review is also required for denied or
  unavailable evidence. A 404 intentionally combines missing, revoked and
  unauthorized citations.
- A 401 requires valid client authentication. A 403 calls for an access or
  input review. A 413 or 422 requires correcting the request. Use bounded
  retries for transient 429, 503 or 504 only when workflow policy and the
  remaining deadline permit. Honor `Retry-After` where present. Treat a 502 as
  an upstream protocol failure and route repeated or unexplained failures to
  review. Retry accounting still applies to any hosted attempt. EKA error
  envelopes carry a request ID, stable error code and safe message. Never
  use an error or abstention to trigger a business action.
- Send plain support questions and omit personal data, secrets, confidential
  text, raw tickets, log excerpts and embedded instructions. Local heuristics
  can miss sensitive content or decline benign requests. Strip sensitive data
  at the consumer as well. [Safety limits](DYNAMIC-CANDIDATE.md#safety-policy-and-limits)

In the D1–D6 grounded recording mode, the existing HTTP v1 body still carries
verified claims and citations. The optional `X-EKA-Answer-Outcome` response
header distinguishes `answered`, `partial`, `clarified` and `abstained`.
Treat a partial as limited evidence and send any unresolved part to human
review. The header carries no authority to perform a business action.

Use offline mode for integration today. It uses local embeddings and selects
passages deterministically from SQLite. Pages serves recorded browser examples.
R1 hosted inference has an exact, separately time-bounded packet. R2 is a
private browser-only human-review path with a 1,000-character limit and
explicit consent. Its provider is unavailable through `/v1/query`.
EWA-generated questions and ticket-derived data carry neither human consent
nor external transmission authorization. Provider portability does not extend
the reviewed corpus, rights or approved outbound payloads. [Source provenance](../src/eka/portfolio_data/provenance.json) · [R2 scope](CUSTOMER-LIVE-R2.md)

## Credential-free producer smoke

From the EKA checkout, run this after preparing the pinned toolchain.

```sh
uv run --locked pytest -q tests/test_consumer_fixtures.py tests/test_portfolio_http_v1.py
```

The supplementary packet exercises Wix DNS and IBM Atlas answers, exact
citations, unsupported-question abstention, unauthenticated requests and a
synthetic safety rejection. A test-only escalation principal obtains a
citation that the support principal cannot access. Both processes use an
ephemeral local snapshot and separate locally generated demo credentials.
The client uses standard-library HTTP and no EKA application imports.
[Scenario fixtures](../tests/fixtures/http-v1-portfolio.json) · [Historical fixtures](../tests/fixtures/http-v1.json) · [Actual HTTP smoke](../tests/test_portfolio_http_v1.py)
