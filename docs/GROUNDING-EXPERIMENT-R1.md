# EKA 3.3 grounding, relevance and abstention

EKA 3.3 starts from the accepted EKA 3.2 development checkpoint
`4f7142960b9de285c0d5c029bc99e5165cf66f30`. Dense remains the
application default. The leading retrieval challenger is RRF with device
reranking and clause selection disabled. This increment uses only new
fictional development scenarios. The accepted evaluations remain historical
evidence. [EKA 3.2 report](SEMANTIC-RETRIEVAL-R1.md)

## Experimental path

The structured path uses a reviewed support catalog with device aliases,
operation terms, firmware requirements, and excerpt-level applicability
bindings. Bindings include the immutable source version and line span. The
evaluator's labels and expected outcomes live separately from the catalog.
Evidence authorization comes from the current SQLite publication. A
catalog binding cannot grant access or make another firmware applicable.

The path resolves the device for each requested part and accepts an
implicit device only through a trusted caller context. An ambiguous
name or insufficient coverage produces `insufficient_evidence`.
Shared documentation must be bound to each applicable device. A
version-sensitive topic without a selected firmware produces
`ambiguous_firmware`, including when the eligible excerpt list is empty.
When eligible excerpts offer different reviewed values for the same
device and topic, the path returns `conflicting_evidence`.

The selector receives only eligible excerpt IDs for each required device
and topic. A draft must select exactly one allowed ID per requirement, or
abstain with a recognized reason. The application copies complete original
excerpts, deduplicates evidence that meets multiple requirements, and
validates the resulting claims through the existing query service.
Authorization and build freshness are checked before generation and again
before release. Selection and review are experimental Python entry points.
The public HTTP v1 schema, Quick Start, offline and hosted demo defaults,
and static preview use the existing application paths.

## Development comparison

```sh
uv run --offline --locked python -m src.eka.evaluate_grounding
```

The [grounding-r1 fixtures](../evaluation/grounding-r1/fixtures.sha256)
contain 21 scenarios. They include implicit and ambiguous names, aliases,
shared evidence, distinct operations on two named devices, firmware
clarification, conflicting source subsets, and apparently relevant
evidence that fails to support a requested condition. The fixed curated
context is loaded without a query embedding or ranking. Each retrieval
cohort supplies its own top eight to all three generation paths. One
deliberately incomplete curated handoff becomes answerable with both
retrievers, which accounts for the changed answerable denominator.

Both prompt conditions use the existing Gemini generation adapter and
extractive ID-selection response format through a deterministic mock.
The existing-prompt mock selects one excerpt by lexical overlap. The
revised-prompt mock has a higher overlap threshold and can select per
explicit clause. These scripted responses exercise the two instruction
and validation paths. Measuring model compliance and the effect of
prompt wording requires actual model responses. The structured condition uses a local
selector over the reviewed device and topic requirements.

| Evidence source | Generation path | Complete answers | False answers / answered | False abstentions / answerable | Correct reason / expected abstentions |
| --- | --- | ---: | ---: | ---: | ---: |
| Curated | Existing prompt mock | 4/10 | 16/20 | 0/10 | 0/11 |
| Curated | Revised prompt mock | 5/10 | 14/19 | 0/10 | 1/11 |
| Curated | Structured local | 9/10 | 2/11 | 1/10 | 9/11 |
| Dense | Existing prompt mock | 5/11 | 16/21 | 0/11 | 0/10 |
| Dense | Revised prompt mock | 8/11 | 11/19 | 0/11 | 1/10 |
| Dense | Structured local | 10/11 | 1/11 | 1/11 | 9/10 |
| Device-aware RRF | Existing prompt mock | 3/11 | 18/21 | 0/11 | 0/10 |
| Device-aware RRF | Revised prompt mock | 6/11 | 13/19 | 0/11 | 1/10 |
| Device-aware RRF | Structured local | 10/11 | 1/11 | 1/11 | 9/10 |

A false answer includes answers to requests that should have abstained,
incomplete answers, and answers with out-of-scope relevance labels such
as the wrong device. Citation integrity measures exact, current citations
independently. It was 20/20, 22/22 and 14/14 for the three curated paths.
Their wrong-device counts were 3/20, 4/19 and 0/11. Structured selection
gained six complete cases and lost one against the paired existing prompt
mock with curated context. It gained five and lost zero with dense, and
gained seven and lost zero with the device-aware challenger. Both retrievers
provided 15/15 labeled groups across answerable cases. With structured
selection their answer outcomes matched. [Per-case results](../evaluation/grounding-r1/results.json)

Structured local p50/p95 with 21 samples per cohort was 0.560/0.851 ms for
curated, 1.663/1.795 ms for dense and 1.979/2.100 ms for device-aware RRF on
Linux ARM64. These measurements include local selection, validation and
evaluator checks. External provider latency remains unmeasured.

### Representative residual failures

- A standard routing excerpt was selected for a request that asked whether
  routing works with the access hatch open. The reviewed catalog modeled
  routing, while the requested operating condition was absent from the
  binding. Exact citation validation passed.
- The curated single-source indicator case released a valid quote while
  the conflicting source was outside the supplied context. Both retrieval
  paths supplied the two contradictory sources and the structured path
  abstained.
- “Shuttle a cold tray” fell outside the reviewed operation vocabulary.
  The structured path abstained even with the intended routing excerpt in
  context. Ambiguity handling and lexical coverage require independent
  semantic review before use with broader language.

Independent review needs to assess claim relevance, all requested
preconditions and device-specific parts, sufficiency of the context,
conflict discovery, and whether the clarification is usable. Exact
citations and catalog or lexical checks are insufficient evidence of
semantic entailment.

## Security, verification and hosted status

The retrieval and grounding reports separate security stops from scope
violations among completed cases. They retain the prior outcomes and
record planned, attempted, completed and unattempted counts. A case
stopped during a repeat is excluded from completed-case and latency
denominators. An injected generation egress denial after one completed
case reports one security stop, two attempted cases and zero scope
violations among the one completed case. Setup denial is explicit even
when no case starts. Unverified fixture manifests and unsafe ledger
permissions produce setup security stops before dispatch. The published development run completed all 189
case-path combinations with zero scope violations and zero security
stops. The older report files and schemas remain preserved.

The locked application suite passed 327 tests on Linux ARM64, including
HTTP v1 consumer fixtures and regressions for invalid selector output,
tenant and firmware applicability, version changes, revocation during
selection, egress stops and partial reporting. The v1, v2, hosted-mock,
retrieval and grounding evaluation gates passed. The mocked hosted and
offline browser paths, static replay, and the non-root ARM64 container
smoke passed.

The single EKA 3.2 hosted preflight found seven attempts left in the
December 10 Pacific-day allowance. The pilot requires at least 29
attempts before retries. EKA 3.3 therefore made zero external provider
calls and incurred $0 in inference charges. The Gemini retrieval pilot
and its expansion remain pending. No hosted generation-quality evidence
was collected in this increment. [Hosted preflight](../evaluation/grounding-r1/hosted-preflight.json)

Keep dense in production and preserve device-aware RRF with clause
selection disabled as the retrieval challenger. Continue evaluating the
structured applicability gate with independent review, focusing on
conditions outside the reviewed catalog and contradictions missing from
the shortlist. Run the pending Gemini retrieval pilot when the shared
ledger can cover the pilot and retries. Keep all experiments opt-in
through independent semantic review.
