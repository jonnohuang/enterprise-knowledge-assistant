# HTTP v1 and EKA–EWA contract

JSON UTF-8. Opaque IDs are strings. Reject unknown request fields. Accept additive optional response fields in v1. Breaking changes require a new major route, fixtures and consumer migration. FastAPI-generated OpenAPI and consumer fixtures must conform to this contract once implemented.

| Route | Request | Success |
| --- | --- | --- |
| GET /healthz | None | 200 with status alive. |
| GET /readyz | None | 200 with status ready when config, active index profile and store agree. Otherwise 503. No paid provider probe or internal details. |
| POST /v1/query | question (trimmed 1–2,000 characters), optional firmware (1–64 characters), optional request_id (UUID correlation hint). Request body ≤16 KiB. | 200 with server request_id, status, claims, evidence and abstention_reason. Query has no business side effect. |
| GET /v1/evidence/{evidence_id} | Opaque ID | 200 with one evidence object. Absent, revoked, deleted, superseded and foreign evidence produce identical 404 responses after authentication. |

Each claim contains text and one or more evidence_ids. Evidence contains evidence_id, document_id, version_id, title, section, start_line, end_line, excerpt and relative url. All cited IDs must appear in evidence. Return status answered with nonempty claims/evidence and null abstention_reason. Return status abstained with empty claims/evidence and one of insufficient_evidence, conflicting_evidence, ambiguous_firmware or unverified_grounding. Absence of authorized results is indistinguishable from absence of corpus matches in the response. All query/evidence responses use Cache-Control: no-store.

Error envelope is request_id plus error object containing code and safe message. Use 401 unauthenticated, 403 authenticated caller without endpoint permission, 404 evidence unavailable, 413 body too large, 422 invalid request, 429 quota, 502 unusable upstream protocol response, 503 unready/unavailable and 504 deadline exceeded. Never expose upstream messages. A structurally valid but ungrounded draft abstains. Use Retry-After when policy supplies a delay. Proposed service deadline 15 seconds, at most one transient retry within deadline and authorized quota. EWA uses a bounded deadline and honors Retry-After within its workflow budget. Correlation IDs confer no access.

## Delegation and integration

See the [EKA–EWA integration guide](EKA-EWA-INTEGRATION.md) for the
supported fixed-principal demo and independent HTTP smoke. The delegated
identity design below is deferred.

EWA calls query over authenticated transport and carries a verifiable delegated user identity scoped to EKA. Future production-like candidate is an audience-bound short-lived delegated token plus verified workload identity. Verify issuer, audience, expiry and authorized calling workload, then resolve tenant/groups in EKA. No privileged fallback on missing delegation, forged claims or an unavailable identity service. Read evidence under the same delegated authority. Local contract tests use injected synthetic identities at the auth boundary. External issuer, token exchange and deployment configuration require later approval.

Treat EKA claim text and excerpts as untrusted workflow inputs. Pass evidence IDs and versions with draft triage recommendations. Re-fetch evidence under the current authorized identity before showing details after resume. A missing or stale citation, abstention, timeout or denial routes to manual review or bounded retry according to policy. It never triggers a write action. EKA has no ticket tools. EWA owns workflow state and approval. Consumer fixtures must cover answered, abstained, validation error, denial, missing evidence and retryable failure. Contract test both producer and an independent mock client.

## EKA 1.5 offline binding and consumer fixtures

Send `application/json` encoded as UTF-8. Optional request fields are
omitted when absent. The server validates the UUID hint and generates a fresh
response ID, including for errors. Error codes used by the demo are
`unauthenticated`, `forbidden`, `evidence_unavailable`, `body_too_large`,
`invalid_request`, `invalid_upstream_response`, `unavailable` and
`deadline_exceeded` for the respective HTTP statuses. The generic offline
503 carries no policy-specified retry delay. EKA 1.6 applies a single-worker concurrency limit and reports 429 when
the query/evidence routes are full. The demo enforces body-read and response
deadline checks. See [runtime limits](DECISIONS.md#eka-16-offline-acceptance)
for timing guarantees and deferred quota and retry policy.

The [standalone fixture file](../tests/fixtures/http-v1.json) contains
request and response pairs with opaque synthetic IDs. The retryable example
includes a policy-supplied delay to exercise consumer handling. The
[independent mock client test](../tests/test_consumer_fixtures.py) uses
these fixtures without EKA runtime imports. The [producer tests](../tests/test_api.py)
exercise the running ASGI application separately.
