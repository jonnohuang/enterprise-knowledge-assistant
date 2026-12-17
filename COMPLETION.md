# Development completion checklist

- [ ] The change meets the acceptance criteria through its normal entry point.
- [ ] Changed behavior and relevant failure or permission cases are covered.
- [ ] Applicable quality gates pass and skipped checks have a reason.
- [ ] The diff contains only scoped changes and has been checked for secrets.
- [ ] Durable decisions and follow-up work are recorded where needed.
- [ ] The handoff states what shipped, what was verified, and what remains.

## R21 recovery evidence by authorized checkpoint

- [ ] Approved base, scope, A disposition and applicable authorizations recorded.
- [ ] Exact node and segment identity, real framework execution, policy-only postprocessor and legacy exclusion proven through normal paths.
- [ ] Actual framework prompt and provider-wire round trip, overflow rejection and evidence reopening proven.
- [ ] Guarded dispatch, revocation, settlement, deadline and limits verified, with per-request and aggregate recording counts reconciled.
- [ ] Public freeze referenced for A. Applicable candidate and configuration frozen before independent selection. Restricted custody and exact private-freeze evidence verified before C, with only redacted evidence referenced.
- [ ] Applicable quality gates and first attempts preserved. Unavailable checks, deviations and IEA disposition reported.
- [ ] Implementation, architecture compliance, engineering acceptance, semantic quality, IEA assurance, owner product acceptance and release status reported separately.
