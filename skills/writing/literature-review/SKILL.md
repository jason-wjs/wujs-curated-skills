---
name: literature-review
description: "Use when researching and writing a source-grounded literature review, survey, or related-work synthesis."
license: MIT
---

# Literature Review

## Citation coverage

For a basic coverage question, use this section alone. A draft can omit
the ledger. For full coverage each cited key needs a bibliography entry
and a valid ledger row with the source, supported claim,
evidence location and disclosure status. A header alone covers no keys.
Verify every claim against its original passage, even after all keys pass.

For a full LaTeX review in the bundled layout, run
`python3 scripts/audit_review.py PROJECT --require-ledger` from this skill's
directory. Resolve missing keys, invalid rows and placeholders. The check
recognizes common literal citations. Inspect custom macros separately.

## Research and writing

Establish the question, scope, comparison unit and retrieval cutoff.
For substantial reviews use the [review plan](assets/review-plan.md),
[source ledger](assets/source-ledger.csv) and
[claim-evidence matrix](assets/claim-evidence-matrix.csv).

For retrieval or technical comparisons read the [evidence workflow](references/evidence-workflow.md).
Prefer versioned papers, appendices, official repositories and model cards.
Verify bibliographic details. Distinguish reported results, derivations,
inferences, conflicts and undisclosed details. Compare like checkpoints,
model sizes, modalities and releases. A ranking alone cannot establish a
mechanism. Cite evidence beside each claim and report gaps.

When editing prose apply the [shared defaults](../general-writing/references/editing-contract.md).
A paragraph edit with supplied citations can stay local. Consult
[LaTeX conventions](../paper-writing/references/latex-project-conventions.md)
only when creating or changing a LaTeX project. Build and inspect a requested PDF.
