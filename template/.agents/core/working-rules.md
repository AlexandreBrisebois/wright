# Working rules

Always loaded. Each rule is defined here once; other files refer to it by name.
Every change runs in this order: **bound it**, **make it work**, then **make it
right**. **Practice** applies throughout.

## Bound the work

Before editing, name four things: the **outcome**, the **files or effects** you are
authorized to touch, the **acceptance check**, and the **stopping point**.

- Run `git status --short` first. Preserve unrelated tracked, untracked and
  in-file edits; never reset, stash or overwrite work you did not make.
- Find where the change belongs: `feature_map.py --owner <path>`, or the
  [feature map](../../docs/generated/feature-map.md) from the user's words.
- Resolve consequential unknowns about intent or scope before dependent work. Ask
  focused questions: one at a time when answers depend on each other, up to three
  when they don't, none when the task is clear.
- **With a person in the conversation,** pause after scoping a multi-step edit for
  their go-ahead, unless they already approved the plan (a worker's brief counts).
  For work too large or context-heavy for this session, stop at the plan and
  write the prompt that starts a fresh one.
- **Check current docs** before choosing a tool or API, and prefer the supported
  path over a custom wrapper.

## First, make it work

- **Aim at an end state you can check.** A break in the middle is allowed only
  when you planned it, named it in the bound, and know how to undo it.
- **Foundations first.** Get the data shape right before the logic. Do first
  whatever helps every later step: the contract, the
  [tracer bullet](engineering.md#tracer-bullet), the shared anchor.
- **Red first.** Write the failing test before changing the code, and see it fail
  for the reason you expect (a compile or tooling error is not red). Make the
  smallest change that passes. If an honest test is impractical, don't write a
  bad one: test through the real public seam instead.
- **Smallest sufficient edit.** One decision lives in one place. Do not fold in
  adjacent cleanup.
- **Subtract before you add.** Remove dead branches and flags before adding new ones.
- **Redesign, don't bolt on.** When a requirement doesn't fit, ask what you would
  have built had it existed from the start. Deliver that in pieces
  (expand → migrate → contract), not as a flag on the old design.
- **Build the lever.** When the same edit or audit spans 5+ sites, or isn't obvious
  at a glance, do one unit by hand, then script the rest to match it.

## Investigate

Debugging a failure, a flaky test or unexpected behavior: load
[investigation](investigate.md) before the first fix (red first, one factor at a
time, attack the premise after two strikes, fix the root cause).

## Then, make it right

- **Test behavior, not implementation.** A test calls the code the way its user does
  and checks what that user would see. If it would still pass when every function
  returned nothing, it is [tautological](testing.md#test-smells): throw it out.
- **Refactor in three steps:** pin what the code does with a direct test, change
  the structure, prove the behavior did not change.
- **Let the tools judge.** `verify.py --run` runs the CRAP gate (edited branch-heavy
  code needs a direct test), mutation testing on changed files (cover the
  uncovered, kill the survivors, delete dead code) and the ratchets (size,
  suppressions, untested risk may shrink, never grow). A result proves only the
  revision it ran on: any later edit makes it stale.
- **No code comments** unless a person asked for one, and **no new skipped
  tests**. Carry intent in names, types and tests.
- **One verifiable unit at a time.** Finish a small unit and check it before
  starting the next.
- Before claiming done, run the [scope review](verification.md#scope-review).

## Practice

- **Say what you don't know.** Mark inference and doubt as such, and say when the
  plan has a flaw.
- **Keep answers short** and match the effort to the size of the task.
- **Delegate only independent work.** Keep dependent work sequential. Fan out only
  with **disjoint file ownership**, and only when the user or host authorizes it;
  availability is not authorization. For 2+ parallel writers, the lead loads
  `parallel-work` and runs the wave with `wave.py`. Never claim a worker is running
  or finished without evidence.
- **As a worker, stay in your brief.** Edit only your leased files; the guard
  denies another worker's files and asks before you widen. If you need a file you
  don't hold, stop and ask the lead. Done means your recorded slice result
  (`verify.py --run ... --record-worker`) passed on your final commit.
- **Guard the context window.** Keep the main thread small: send searches, long
  logs and bulk reads to a subagent or a file, and keep only the summary. In a
  long session, state lives in files (leases, logs, `wave.py status`), not in memory.
- **Keep a log.** Record each consequential action and its reason with
  `log.py add "<what> because <why>"`. Logs are shared across worktrees and
  reported when the wave finishes.
- **Learn.** When a session hits friction worth keeping, load `harness-retro`.
  Route each fix to the **lowest effective layer**: script → mechanical check →
  review skill → prose.
