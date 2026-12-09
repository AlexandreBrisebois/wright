---
name: harness-retro
description: Post-session retrospective that turns observed agent friction into the smallest durable harness fix (script, check, review rule, or prose) and prunes stale instructions. Use after a non-trivial session, a repeated mistake, a verification miss, or when the user asks to improve the agent instructions.
---

# Harness retrospective

Turn observed friction into minimal, durable harness improvements without adding
prose sediment.

## 1. Collect

List only friction **observed in this session**: wrong navigation, repeated
failures, missed checks, drift between docs and code, rules that were ignored or
misread. Drop one-off environment glitches and hypothetical improvements.

## 2. Route each item to the lowest layer that prevents it

1. **Script or generated map:** a discovery command, a generated index, a
   deterministic fix. *Build the lever:* when 5+ sites repeat, script N-1.
2. **Mechanical check:** a hook, a `scripts/harness/check.py` rule, a lint rule or
   test, or a CI job. Add it to the
   [rules and enforcers](../../core/verification.md#rules-and-their-enforcers)
   table.
3. **Review rule:** one targeted line in a `review-*` skill, when judgment is
   required.
4. **Prose:** a 1–2 line pointer in the single owning core file or skill, used
   only when nothing above fits.

Ask: *should this live in the repo instead of agent memory?* If the repo can own
it, move it there and drop the memory.

## 3. Prune and report

Delete or compact any stale, duplicated or never-followed instruction the session
exposed. Prefer net-negative line counts. Output:

| Friction | Layer | Proposed change | Pruned |
| -------- | ----- | --------------- | ------ |

Stop for user approval before editing harness files outside an authorized task.
Then run `python3 scripts/harness/check.py`.
