---
name: review-defects
description: Read-only defect review of a diff (working tree or commit range) for bugs, regressions, broken invariants, data loss and missing guards. Use only when the user asks for a code or defect review. Not for style or design quality; use review-quality for that.
---

# Defect review

Load [shared review context](../../core/review-context.md) first. Find defects the
change introduces that the author would want fixed. Judge code, not authors.

## Trace and challenge

Read the whole diff, then trace each affected path through its real callers and
dependencies. Keep going after the first defect. Look especially for:

- **Partial failure:** writes before fallible calls, cleanup that runs only on
  success, early returns that leave state inconsistent, lost or orphaned work.
- **Check-then-use:** external or async state that can change in between.
- **Retries, concurrency, unknown outcomes.** Report a race only with an
  interleaving the actual callers can produce.
- **Seams:** contract ↔ generated client ↔ consumers ↔ mocks agreement.
- **Silent fallbacks:** optional dependencies or `x ?? new X()` defaults that skip
  required behavior.
- **Coordinator bypass:** a mutation of shared state (an aggregate, a schedule, a
  ledger) that skips its coordinator, lock, or revision/idempotency token. Under
  parallel writers and retries, this is where lost updates come from.
- **Wiring divergence:** dependency lifetimes or composition that differ between
  production startup, background workers, and the test host, so tests pass on a
  graph that never runs in production. Scoped state captured into longer-lived
  objects.
- Patterns this project has been bitten by (add them here as they appear).

A changed behavior whose only test is tautological or side-channel counts as
untested: report the defect as unproven by tests, not as covered.

Before reporting, **try to disprove the finding**: read the triggering caller,
input, dependencies and guards. For high-severity or cross-seam findings, give the
[evidence rung](../../core/verification.md#evidence-ladder) reached.

## Threshold

Report only discrete, fixable defects that this change introduces or makes worse,
that have real correctness, data, security or performance impact, and that have a
confirmed trigger. Exclude intended behavior, style, naming, docs, alternative
designs, speculative inputs and lint duplicates. Security findings need a
reachable exploit path. Trace generated-output defects back to their source. No
praise and no finding quota.

## Report

- **Signal:** `true` (at least one confirmed defect), `false` (full coverage,
  none found), or `not assessed` (material gaps and nothing confirmed).
- **Findings,** ordered by consequence, one per cause. Each is anchored to the
  changed lines (≤10-line range) and has a title, severity (High / Medium / Low),
  confidence, and one paragraph covering trigger → defect → impact → smallest fix.
  Include at most 3 lines of code.
- Unconfirmed candidates go under **Limitations**, not findings.
- End with the reviewed identity and scope, coverage limits, and checks not run.

On re-review, keep a finding only while its triggering path still exists in the net
change.
