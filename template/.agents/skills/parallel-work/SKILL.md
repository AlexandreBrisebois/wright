---
name: parallel-work
description: Run 2+ concurrent writer agents (a swarm, crew or team) on one codebase with wave.py, covering the placement check, the tracer-bullet anchor, file leases, worktrees, worker briefs, slice-only verification, single-lane integration and cleanup, resumable after a break. Use when the user or an approved plan authorizes parallel writers. Not for single-agent edits or read-only fan-out.
---

# Parallel work runbook

Follow the [delegation rules](../../core/working-rules.md#practice). The lead
plans, anchors and integrates; workers write only their own files. `wave.py`
runs each step and refuses the unsafe ones, and it keeps the wave's state in the
git common dir. **After a break or a context compaction, start with
`python3 scripts/harness/wave.py status`.**

Stay single-agent when the slice touches about 4 files or fewer, or is tightly
coupled. Coordination costs more than it saves there.

## 1. Plan (lead)

```bash
python3 scripts/harness/wave.py plan saved-list checkout \
  --goal saved-list="Save a recipe from search" --goal checkout="Pay with a saved card" \
  --tracer "<the end-to-end test command for this wave>"
```

Workers are feature ids (one manifest in `.agents/features/` each: the natural
placement) or `name:path,path`. `plan` runs the `review-modularity` Mode A check
and exits 0 (GO) only when, for every worker, no file is owned twice, no owned
file is a YES hotspot, no file is frequently co-changed with another worker's
files, and slice verification is narrow rather than the whole suite.

On NO-GO, fix the placement: anchor shared files in phase 0, divert hotspot work
into a new seam, merge coupled workers, or give unowned paths a feature manifest.
Do not fan out on a NO-GO.

## 2. Anchor, then start (lead, serial)

Land the anchor and **commit it** before `start`; every worktree branches from it.

1. **The tracer bullet:** the thinnest connected path through every layer the
   wave touches, with one end-to-end test passing (see
   [tracer bullet](../../core/engineering.md#tracer-bullet)). Its command is the
   `--tracer`. Without it, workers build layers that first meet at integration,
   which is where swarms lose days.
2. **Shared items:** contract changes and regenerated clients, shared types and
   interfaces, per-domain registration files, copy keys, test-suite registration.
3. **Pins:** a direct test for every module `plan` listed under "pin first", so
   no worker refactors untested branch-heavy code.

```bash
python3 scripts/harness/wave.py start --ttl 4h
```

`start` refuses uncommitted changes, an unpinned CRAP-risk module, or a red
tracer. Then it claims each worker's lease, creates a worktree per worker
(`../<repo>-<worker>`, branch `swarm/<worker>`: the guard identifies the worker by
the branch, so no environment setup is needed) and writes each brief to
`.git/wright/briefs/<worker>.md`.

Hand each worker its brief and have it work in its worktree; don't let the host
create a different worktree for it. A worker that runs servers or end-to-end
tests also needs distinct ports, databases and output folders through
environment variables; a worktree alone does not isolate processes or ports.

## 3. Workers (parallel)

The brief carries the goal (stated as how it widens the tracer), the worktree,
the owned files, red first, the slice checks from `verify.py --plan`, the tracer,
the log and lease-renew commands, what is forbidden, and the stop condition.
Done means the worker committed, then ran its slice with `--record-worker` and it
passed. Any later edit makes that record stale.

## 4. Integrate (lead, one at a time)

```bash
python3 scripts/harness/wave.py status            # who is ready
python3 scripts/harness/wave.py integrate saved-list
```

Integrate in dependency order. Read the worker's log first
(`log.py show --worker <w>`): it explains the diff. `integrate` refuses when the
worktree has uncommitted work, the slice result is missing, failed or stale, the
branch touched another worker's leased files (`lease.py check`, which also
covers hosts without the guard hook), or the merge conflicts. In a conflict on
generated files, reset them to the anchor and regenerate; never hand-merge them.
After the merge it reruns the tracer; if that is red, fix it or undo the merge
before integrating anyone else.

## 5. Finish (lead)

```bash
python3 scripts/harness/wave.py finish [--drop <worker>]
```

`finish` runs `verify.py --run` once on the whole wave (CRAP gate, mutation on the
changed files, ratchets). If anything fails, the leases stay so the swarm can fix
it. On success it runs `ratchet.py --tighten` to lock in any debt the wave paid
down, releases the leases, removes the worktrees that are safe (merged, clean,
unleased; uncommitted work is kept for a decision) and prints the combined log for
your report. Optionally run `review-defects` and `review-quality` in parallel with
fresh context.

## Long-running sessions

- Before each wave, run `swarm_audit.py`. Hotspots that keep blocking fan-out are
  the backlog for the next anchor phase.
- After each wave, run `harness-retro` on the friction you saw: conflicts, guard
  denials, union verifies, stale results, and workers that needed unowned files.
- Leases expire; `status` shows the minutes left. A worker whose lease expired is
  stalled: check on it before you reassign its files. Workers renew with
  `lease.py renew`.
- `worktree.py` lists leftover worktrees from older waves; `--clean` removes only
  the safe ones.
