---
name: review-quality
description: Read-only review of a diff for avoidable complexity, weak or fake tests, duplicate systems, dead code and poor fit with established repository patterns. Use only when the user asks for a quality, slop or maintainability review. Not a bug hunt; use review-defects for that.
---

# Implementation quality review

Load [shared review context](../../core/review-context.md) first. Look for
low-trust work that creates bugs, review burden or maintenance cost because it does
not understand the repository.

## Understand before rating

Establish the intended behavior and trace each affected flow. Read nearby
patterns and tests. Then look for:

- Wrong assumptions, broken flows, bypassed rules, duplicate systems.
- **Weak tests:** check every new or changed test against each
  [test smell](../../core/testing.md#test-smells), and name the smell:
  - *tautological:* the expected value recomputes the production formula;
  - *side-channel:* it asserts through storage, logs or private state when the
    public seam already exposes the outcome;
  - *empty-return fake:* it would pass if the target returned `[]`, `null` or a
    stub, or it only asserts that a mock was called.
- **Unpinned refactor:** the diff restructures a branch-heavy module without a
  direct test that pinned its behavior first (`crap.py --gate` catches the absence;
  you judge whether the test really pins behavior).
- **Missing tracer:** a cross-layer change whose tests each stop at one layer, with
  no test driving the outermost seam end to end.
- **Accretion:** new flags or modes bolted onto an overloaded shared file
  instead of a clean seam, and new suites appended to catch-all test files.
  Existing god-classes are debt, not patterns to imitate. Charge the diff when it
  makes a hotspot worse; don't demand refactoring unrelated code.
- **Blast-radius widening:** the change adds a hub edit or an unclassified path,
  so `verify.py --plan` for its files grows from a slice to the whole suite.
  Every later parallel slice pays for that.
- Dead code, unused helpers, abandoned approaches, stale comments, and comments
  that narrate the editing history.
- Scope much larger than the result.

Necessary complexity is not slop. Diff size and style preferences are not
evidence. Do not charge the change for pre-existing problems. Explain why any
simpler option you propose keeps the required behavior.

## Report

Start with **Signal: Low | Medium | Large** (or `not assessed` with the blocker).

- **Low:** at most isolated small issues.
- **Medium:** a central wrong assumption, repeated low-trust work, or weak checks
  on important behavior. The core can still be repaired.
- **Large:** a widespread problem or a wrong core approach; substantial rewrite.

Give the two strongest independent reasons (don't invent a second), then the
findings, anchored and ordered by consequence, each with evidence, impact and the
smallest fix. Refer to a defect-review finding instead of repeating it. End with
scope, coverage limits and checks not run.
