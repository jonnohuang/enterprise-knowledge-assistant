---
name: review-changes
description: Review a scoped diff for regressions, security issues, and verification gaps.
---

1. Confirm the review base and intent. Read the diff and enough surrounding code to trace callers and affected behavior.
2. Prioritize correctness, authorization, data handling, failure recovery, and missing coverage. Run relevant checks where feasible.
3. Report actionable findings in severity order with file and line, triggering conditions, and impact. If there are no findings, say so and note verification gaps.
