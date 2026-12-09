---
name: review-modularity
description: Measure where parallel agents will collide and decide placement. Mode A checks a planned change or fan-out before editing (placement and ownership table, GO/NO-GO). Mode B audits a diff, area or repository for choke points, hotspots and test monoliths. Use before fanning out writers, when planning a multi-file change, or when asked for a modularity or SRP audit. Read-only.
---

# Modularity and swarm-friction review

Read-only: produce a placement plan or ranked findings. Never edit, stage, or
authorize unrelated refactors. Load
[shared review context](../../core/review-context.md) when reviewing a diff.

Gather numbers before opening files. `scripts/harness/swarm_audit.py` ranks
**swarm friction**, never raw size:

> context cost (LOC) × contention (churn, co-change peers) × change risk (untested
> branching, "CRAP risk") × blast radius (share of checks `verify.py` selects)

Thresholds live in `.agents/swarm.json`; tune them for the stack.

## Mode A: before editing or fanning out

```bash
python3 scripts/harness/swarm_audit.py --paths <planned files>
python3 scripts/harness/swarm_audit.py --workers <name>:<paths,dirs/> ...   # fan-out
python3 scripts/harness/verify.py --plan <planned files>
```

Answer three placement questions for each slice:

1. **Hotspot diversion:** does it touch a YES hotspot? If so, name the new seam the
   behavior goes into instead (see [swarm-ready shape](../../core/engineering.md#swarm-ready-shape)).
2. **Choke points:** does it append to a hub that unrelated features also edit
   (registration, routing, model config, mocks, CI matrix, catch-all tests)? If so,
   name the per-domain file to create.
3. **Blast radius:** is `verify.py --plan` narrow? If it is a union or the whole
   suite, classify the paths or move the code.

Output this table, then GO or NO-GO:

| Slice | Planned files | Hotspot / choke point avoided | Slice checks | Parallel-safe |
| ----- | ------------- | ----------------------------- | ------------ | ------------- |

## Mode B: audit a diff, area or repository

```bash
python3 scripts/harness/swarm_audit.py [--area <substring>] [--include-tests] [--format json]
```

Then judge the top candidates against these criteria:

- **Reasons to change:** how many independent features or actors must edit this
  file?
- **Dependency honesty:** constructors with about 6+ injected collaborators,
  components threading about 12+ props or hooks, or `x ?? new X()` fallbacks.
- **Choke points:** central registries, dispatch `switch`es and routers that
  every slice appends to.
- **Test monoliths:** catch-all suites where independent features collide at the
  end of the file.
- **False positives:** do not recommend refactoring a stable leaf (low churn, few
  co-change peers, tested) or a subtle concurrency or transaction state machine
  unless an approved change already targets it. For an untested, branch-heavy
  file that a change will touch, recommend pinning its behavior with a test first.

## Report

Start with **Signal: Low | Medium | Large** (or `not assessed`, with the blocker).
List findings from greatest swarm impact to least, each with: target and metrics,
tangled responsibilities, how parallel agents fail on it (conflicts, union verify,
lost updates), the bounded remediation (which seam, which anchor), and a verdict of
`YES` / `CONDITIONAL` / `NO-DEFER`. Remediations that recur become
[ratchet rules](../../core/verification.md#rules-and-their-enforcers). End with
scope, coverage limits, and checks not run.
