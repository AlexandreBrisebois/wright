# Verification

## Definition of done

Claim completion only when, for the selected scope:

1. The approved contract or specification is satisfied.
2. Regression and acceptance tests exist and pass.
3. `python3 scripts/harness/verify.py --run` passes for the changed paths.
4. The [scope review](#scope-review) is clean.

A check that did not run is not a pass. Neither a commit message nor the absence of
errors is proof.

## Report every check with one result

| Result           | Meaning                                                              |
| ---------------- | -------------------------------------------------------------------- |
| `passed`         | Ran to completion and succeeded                                      |
| `failed`         | Ran and found a problem                                              |
| `blocked`        | Could not run: missing service, tool, permission or data             |
| `not-run`        | Applicable but deliberately skipped or interrupted                   |
| `not-applicable` | Does not apply to this change class                                  |

Report them separately. A passing static check never cancels a blocked live check.
Run required checks independently: do not chain them with `&&` so that the first
failure hides the rest.

## Evidence ladder

For contract, data or cross-seam changes, name the 1–2 safety facts the change
relies on and the highest rung reached for each:

`1 claimed` → `2 file:line` → `3 walked the failing path` → `4 repro test` → `5 live stack`

Mark anything below rung 4 as `unproven` in the report.

## Checks by feature

`verify.py` selects checks from the changed paths, using the feature manifests in
`.agents/features/*.json`. Each feature (or shared domain such as the harness or
design system) owns one manifest: its paths, tests, spec, entry points and checks.
The same manifests drive the [feature map](../../docs/generated/feature-map.md),
`lease.py claim --feature` and `swarm_audit.py --workers <feature>`, so a new
feature adds a file and never edits a shared table. A path that no manifest
claims runs **every** check: verification is never silently reduced. Use `--plan` to see the selection, the
reasons, and the blast radius before editing. A planned file whose blast radius
is the whole suite is a placement problem (see `review-modularity`).

Exit codes for check commands: `0` passed, `77` or `127` blocked, `78` nothing to
check (not-applicable), anything else failed. Unfilled setup (a double-braced token
in a check command or a harness file) is reported once as blocked, "setup
incomplete"; `check.py --setup` lists the checklist.

Record results with `--record` or `--record-worker`. Each record carries the
revision it ran on (HEAD plus uncommitted and untracked changes); after any edit
it is stale, and `verify.py --status` says so. Never report a stale result as
current. A timeout or interruption counts as
`not-run`.

## Rules and their enforcers

Each hard rule names its mechanical enforcer. A rule without one is a candidate for
`harness-retro`.

| Rule                                                   | Enforcer                                                      |
| ------------------------------------------------------ | ------------------------------------------------------------- |
| Protected and generated paths are not hand-edited      | `.agents/hooks/guard.py` + `.agents/protected-paths`          |
| Harness links, skills, shims and budget stay valid     | `scripts/harness/check.py` (CI: `harness` workflow)           |
| No `[DEBUG-xxxx]` probes left behind                   | `scripts/harness/check.py --diff`                             |
| Legacy debt (big files, banned patterns) never grows   | `scripts/harness/ratchet.py` + `.agents/ratchets/*.json`      |
| Edited branch-heavy modules get a direct test          | `scripts/harness/crap.py --gate` (via `verify.py`) + `crap-risk` ratchet |
| Tests can fail: no tautological, hollow or fake tests  | `scripts/harness/mutate.py` (via `verify.py`; hollow mutant) + `review-quality` for what mutants miss |
| Don't silence the compiler, type checker or linter     | `type-suppressions` ratchet                                   |
| No unrequested code comments                           | `code-comments` ratchet                                       |
| No new skipped or focused tests                        | `skipped-tests` ratchet                                       |
| Features own disjoint paths; every spec has a feature   | `scripts/harness/feature_map.py --check` (via `verify.py`)   |
| Worktrees are removed only when merged, clean, unleased | `scripts/harness/worktree.py --clean`                        |
| Parallel writers stay in their own files               | `.agents/hooks/guard.py` (leases, in any worktree) + `lease.py check` at integration (all hosts) |
| A result proves only the revision it ran on            | `verify.py --status` / `--record-worker`; `wave.py integrate` refuses stale results |
| Waves follow plan → anchor → integrate → finish        | `scripts/harness/wave.py` (refuses NO-GO, dirty anchor, red tracer, unpinned risk) |

## Scope review

Before verify, inspect `git status --short` and the full diff, including new and
deleted files. Confirm that every change is needed for the outcome, remove
task-local leftovers without touching unrelated work, and check both the intended
behavior and the failure paths. Later edits invalidate earlier results.
