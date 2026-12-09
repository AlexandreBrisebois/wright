# Usability lens

Judge the experience as the project's real users live it. Take **who they are
and their conditions** from the [north star](../../../AGENTS.md#north-star) (for
example "a parent at 5:15 PM, one hand busy, plans changing"). If it names none,
use these defaults and say so: one hand busy, attention divided, plans changing,
someone coming back after an interruption, or a different person finishing the
task. Apply this lens only to the selected scope;
use these situations as review scenarios, not as feature requests.

## Don't make me think

For the selected flow, can the person tell at a glance:

- Where am I, and what is the current state?
- What is the obvious next action?
- What will happen if I take it?
- Did it work, and what happens next?
- How do I change my mind or recover?

Prefer recognition over recall, familiar words over internal jargon, and
action labels that name the outcome ("Save recipe", not "Submit").

- **Respect satisficing.** Flag stacked banners, cluttered rows or redundant
  status that push the main task off a 320px screen or force reading before
  acting.
- **Separate slips from mistakes.** Prefer an immediate, reversible action with
  undo over a confirmation dialog. Reserve confirmation for destructive or
  irreversible actions.
- **Remove middlemen.** Flag unnecessary intermediate screens, extra sheets and
  "Review" gates when an immediate save plus recovery would work.

## Real life happens

- **No vanishing errors.** An actionable failure stays until it is retried,
  resolved, or the context changes.
- **No unsolicited jumps.** After a recovery action, keep people where they were.
- **No layout shift under a finger.** Async updates never move a control someone
  is about to tap.
- **Work survives interruption.** Leaving and returning, or another person taking
  over, preserves what was done and shows the current shared state honestly.
- **Honest outcomes.** No guilt, false urgency, deceptive defaults, or
  celebration that overstates what happened. Finishing or leaving is a valid next
  step; "no dead ends" does not mean inventing more tasks.

## One interaction grammar

The same meaning uses the same term, control, save model and recovery path
everywhere. Before proposing a new pattern, compare with the nearest existing
screens. This matters most when many agents build in parallel: without this check,
N agents produce N patterns. Flag an existing pattern when it causes friction
instead of copying it.

## Findings

For each material finding: the concrete visible evidence, the consequence for
attention, effort or trust, and the smallest useful fix. Prioritize blocked tasks,
lost work and misleading state over extra decisions and visual polish. Findings may
be empty. A screenshot cannot establish behavior.
