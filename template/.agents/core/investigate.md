# Investigate

Load when debugging a failure, a flaky test or unexpected behavior.

- **Red first** applies to bugs: before theorizing, run one fast command that
  reproduces the exact symptom. Repeat intermittent failures until they
  reproduce reliably.
- **One factor at a time.** For each probe, write down the observation, the
  hypothesis and the predicted result.
- **Attack the premise after two strikes.** When two fixes that share one premise
  fail the same check: revert the speculative edits, write the premise as one
  falsifiable sentence, and count which actors write the state it is about. If
  more than one writes it, remove the extra assignment (one writer) before any
  fix #3. Otherwise run one probe that separates true from false.
- **Fix the root cause.** Reproduce it, then fix the cause. A guard that only hides
  the crash is not a fix.
- **Tag temporary probes** with `[DEBUG-xxxx]` (4 hex chars) so they are easy to
  find and remove before verify.
- Start where the problem was reported and trace across seams; never infer
  behavior from a name.
