---
name: review-spec
description: Read-only review of whether a diff delivers the approved specification, scenario by scenario, with no unrequested scope. Use when the user asks to check a change against its spec, issue or acceptance criteria. Not for code defects or quality.
---

# Specification fidelity review

Load [shared review context](../../core/review-context.md) first. Judge the net
change against approved intent only; do not mix in defect or quality ratings.

## Checklist

1. **Requirements and scenarios:** compare code and tests with each requirement and
   acceptance scenario in the contracts named in AGENTS.md. Flag scenarios that are missing,
   partial or contradicted, and scenarios without a test.
2. **Language and design fidelity:** check user-facing names and copy against
   [ontology](../../core/ontology.md) "Avoid" terms and any approved designs.
3. **Scope creep:** flag behavior, endpoints, UI or cleanups that were added
   without authorization.
4. **Tracer first:** for a cross-layer change, check that the plan's first task
   (and the first test landed) is a [tracer bullet](../../core/engineering.md#tracer-bullet)
   through every affected layer. Flag a plan that builds layers separately and
   integrates at the end.

## Report (≤ 400 words)

Start with **Signal: pass | fail | not assessed** (use `not assessed` when the
spec is missing or coverage is incomplete). Group findings under **Missing /
partial scenarios**, **Language & design drift**, **Scope creep** and **Tracer**, omitting
empty groups. Anchor each finding to `file:line` and the scenario it concerns. End
with the base SHA and scope, coverage limits, and checks not run.
