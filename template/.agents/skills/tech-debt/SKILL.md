---
name: tech-debt
description: Find, measure, rank and clear technical debt that makes agents spend more tokens, time or retries to build and test this project. Use when asked to hunt, audit or pay down debt, remove comments, skipped or flaky tests or dead code, speed up agent work or cut token cost. Not for reviewing a diff (use review-quality) or for one session's friction (use harness-retro).
---

# Technical debt: lower the cost of the next change

Debt is either a violation of the zero-tolerance rules below, or anything else
that raises what an agent pays to make a correct change: bytes read, bytes of
command output, seconds waiting for feedback, retries, or collisions with other
writers.

## Zero tolerance

Debt whatever it costs: never deferred for a low score or called deliberate.

| Rule | Meaning | Resolution |
| --- | --- | --- |
| No unrequested comments | A comment exists only when a person asked for it, doc comments and commented-out code included | Delete it; carry needed intent in names, types and tests |
| No skipped tests | No skip, focus, todo or conditional skip, environment-gated ones included | Run it in a gate that provides what it needs and fails without it, or delete it |
| No flaky tests | A test that passes and fails on the same inputs is broken; passing on retry is failing | Fix the cause or delete it; never add retries, longer timeouts or sleeps |
| No dead code | Nothing unreachable, unreferenced or read only by its own tests; no unused options, scripts or docs | Delete it, then whatever only it used |

The `code-comments` and `skipped-tests` ratchets stop new ones and hold the
backlog in their baselines. Dead code and flaky tests have no automatic check.
Generated output is out of scope; fix its generator. When you delete a test,
state which behavior is no longer covered.

## Choose a mode

- **Hunt** (default): measure and rank. The only file it may write is the ledger,
  `docs/tech-debt.md`.
- **Clear:** pay down one ledger item the user selected.

## Hunt

Measure before reading source, and record the command and number for every
finding. Send long output to a temporary file and read only the lines you need.
A hunt must cost less than it saves: one measurement pass per row, repeated runs
only to confirm a named suspect, and stop once five findings outside zero
tolerance are confirmed.

| Cost | How to measure | Typical debt |
| --- | --- | --- |
| Retries | Failed commands, reruns and re-edits in local session transcripts (count by script); repeat fixes in `git log` | Flakes, hidden prerequisites, errors that do not name the fix. Usually the largest cost: check first |
| Startup context | `wc -c` on everything the load table pulls in for a typical task | Repeated rules, always-loaded detail |
| Source context | `python3 scripts/harness/swarm_audit.py`, then `review-modularity` | Large files read often |
| Output noise | Bytes printed by a passing and a failing run of each check | Warnings, progress spam, full dumps where a summary would do |
| Feedback time | `seconds` per check in a `verify.py --run --record` file for a one-file change | Narrow edits that trigger broad suites, the same suite run twice, fixed sleeps |
| Untrusted evidence | Baselines in `.agents/ratchets/`; checks reported `blocked` | Tests that never run, suppressions that hide findings |
| Dead weight | The stack's unused-code tool; `git grep` for each script and doc | Code and instructions that are read but do nothing |
| Harness drift | Run each command `AGENTS.md` and `.agents/` name | Stale paths, checks that cannot fail |

Report a count for each zero-tolerance rule, zero included. Count transcripts;
never copy their contents. Confirm each candidate in source and try to disprove
it: a number without a confirmed cause is a lead, not a finding. Bytes and
seconds are stand-ins for tokens, so call them that, and never claim a saving
from one before-and-after run.

Rank by **saving per change × how often it is hit ÷ effort**, using `git log` for
how often. Each ledger entry stands alone, so an agent can take it without
investigating again:

```markdown
### TD-<n>: <cost in one line>

- Evidence: `<command>` → <baseline number>; <file:line>
- Cause:
- Fix: <smallest change, subtraction first>
- Owned files:
- Done when: `<command>` → <target number>, and verify passes
- Risk:
```

Report the counts, the top five other findings and what you did not measure, then stop.

## Clear

1. Re-run the entry's evidence command. If the number no longer holds, remove the
   entry and report that.
2. Pin behavior with a test at a public seam before restructuring untested code.
3. Change one entry at a time, preserving behavior and contracts. For 5+ similar
   removals, do one by hand and script the rest.
4. Where the problem can recur, add a mechanical check before adding prose
   (`harness-retro` layer order).
5. Re-measure, run `verify.py --run`, then `ratchet.py --tighten`. Report before
   and after, and remove the entry.
