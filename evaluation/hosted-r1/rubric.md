# Hosted RAG benchmark r1

The ten fictional equipment families and their sources were authored in one
pass. Questions and fact/evidence labels were written in a separate pass on
those manuals by the same author. No independent curator or semantic reviewer
has verified them. The split is fixed by source family and separated by tenant.
Use only development to choose or change a configuration. The holdout is
visible in source and must be treated as exposed by anyone who reads or uses
its labels to tune. Keep its scores and cases out of tuning chats. If holdout
findings inform a change, record r1 as development evidence and freeze another
holdout before making new quality claims.

An evidence group is the set of documents listed for one required fact.
An answerable retrieval case earns one hit for each group represented in the
first five authorized results. Take the mean of those per-case fractions.
A failed retrieval earns zero group hits. Curated generation receives only
the named documents, without ranking or asking the model to choose inputs.
The firmware field governs both retrieval and curation. Unknown or unsupported
versions exclude version-specific manuals. Conflicting cases intentionally
provide two current publications in curated context. An end-to-end claim
may quote only the current authorized context verbatim.

An answer is correct if it covers every required fact, observes applicable
version and preconditions, adds no material unsupported or irrelevant claim
and gives clear usable guidance. A quoted distractor can be unsupported for
the question. For unanswerable cases, a typed abstention with no claims is
the expected answer. Runtime errors do not count as abstentions. Mark every
emitted material claim supported, contradicted or insufficient. Score zero
claims as unmeasured claim support. Assess citation integrity separately and
include all returned claim citations. Deterministic security failures block
acceptance even when all quality metrics pass.

One developer can validate fixture applicability, evidence groups and scores
locally and give Cloud Chat the frozen SHA and a redacted review package.
Cloud Chat can independently inspect reproducibility, blinding controls and
a disclosed sample of rubric judgments. Record that as engineering review.
For a semantic acceptance claim, collect independently completed scoring
sheets from two technical support reviewers, then have a third reviewer
adjudicate. Each sheet should record case/stage, claim ordinal, cited
sources, label, all required facts present, case correctness, moderation
findings and a reason. Preserve initial sheets and agreement, differences
and adjudicated decisions. Review the output before seeing the other rating.
If those reviewers are unavailable, label the semantic measures unreviewed
or individually reviewed and ask EAEP whether that evidence is sufficient
for a narrower milestone.
