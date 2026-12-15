# Wright

An agent harness for projects where many coding agents work on the same codebase
at once, over long sessions. It provides:

- **One protocol for every host** (Claude Code, Codex, Gemini CLI, GitHub
  Copilot, Kiro), with context loaded only when it is used.
- **Code kept in a shape where fan-out is cheap.** Collisions are measured,
  ownership is enforced, and debt is ratcheted so it can only shrink.
- **Design without taste.** A designer skill works from boards first, and scripts
  compute contrast and lint copy

## Install

```bash
uv tool install git+https://github.com/AlexandreBrisebois/wright.git
```

Then, for each project:

```bash
wright /path/to/project --name "My Project"
wright /path/to/project --verify    # harness check, ruff and pyright, each reported
```

From a clone, `pipx install /path/to/wright` gives the same `wright` command, and
`python3 install.py` works in its place without installing anything.

To pick up a newer Wright later (`uv tool upgrade wright`, or `pipx upgrade wright`):

```bash
wright /path/to/project --update --dry-run   # what would change
wright /path/to/project --update             # --update-core and --update-packs
```

`--update-core` covers `scripts/harness/` and `.agents/hooks/`, the harness's own
code. It also adds ratchets and skills that are new since you installed, once
each: delete one and it stays deleted. It never changes your `AGENTS.md`, rules,
skills, features or existing ratchets. A file you edited is kept and listed with a
`diff` command; `--force` replaces it.
`.agents/wright.lock.json` records what was installed so edits can be told apart.
Commit it. A project installed before it existed has no record: files that differ
are kept until you review them and use `--force`. Untouched scripts from an earlier
release are recognised and updated.

An upgrade does not rewrite your working rules. To state the newer rules in prose
as well, compare your `.agents/core/working-rules.md` with
[Wright's](template/.agents/core/working-rules.md) and copy over what you want.

`--verify` exits 0 when all three pass, 1 on a failure and 77 when ruff or pyright
is not in the project's `.venv/bin` or on `PATH` (reported as `blocked`).

### Install with an agent

Tell your coding agent: *"Install Wright into this project, following the
'Install with an agent' section of the Wright README."* Nothing prompts, every
step has an exit code, and the agent needs no path to Wright.

1. `wright --list-packs`. If that fails: `uv tool install git+https://github.com/AlexandreBrisebois/wright.git`
   (or `pipx install` the same URL).
2. From the project root: `wright . --name "<project name>" --pack auto`. This
   writes only what is missing, picks packs from the project's files, and prints
   a setup checklist.
3. Every `skipped <file>` line carries the merge steps for that file. Do them,
   then run `wright .` again; it is safe to repeat.
4. Fill the checklist (`python3 scripts/harness/check.py --setup` lists it
   again), starting with the north star in `AGENTS.md`. Ask the user for the
   purpose and who uses the product; do not invent them. Passing `--purpose` and
   `--users` in step 2 does the same.
5. `python3 scripts/harness/check.py --write-index && python3 scripts/harness/feature_map.py && python3 scripts/harness/check.py`
   must exit 0.
6. `wright . --verify`. Exit codes: 0 all passed, 1 a check failed, 77 ruff or
   pyright is not installed (blocked, report it; it is not a failure), 2 bad usage.

Never use `--force` here (it overwrites the files the user filled in), and leave
committing to the user.

Pass `--purpose`, `--users` and `--contracts` to leave nothing to fill: the setup
and test commands are derived from the project.

Language packs (`python`, `typescript`, `dotnet`, `go`) supply the baseline
checks, so `.agents/features/app.json` is written only for a language no pack
covers. New checks use the project's own scripts and are tried once. A lint or
format check that fails on today's code is loosened or left out; tests and type
checks are always kept and reported. This runs the project's build and tests;
`--no-probe` skips it. A mutation tool that is not installed is left off, the Go
race check is added only when it passes, a project with `openspec/` gets a strict
validation check, and Python mutation uses `unittest` where pytest is absent.

The installer never overwrites existing files (`--force` to override; `--dry-run`
to preview). It creates the `.claude/skills` symlink and **freezes existing debt as
ratchet baselines**, so an old codebase starts out passing and can only get
cleaner. It then runs the harness check; the `{{PLACEHOLDERS}}` it lists are your
setup checklist. When they are filled or deleted:

```bash
python3 scripts/harness/check.py --write-index && python3 scripts/harness/check.py
```

## Troubleshooting

**1. Lint fails on the harness files.** Ruff's rules are your project's, not the
harness's. Keep the harness out of them. The python pack's recommended config
(`.agents/packs/python/pyproject.recommended.toml`, python pack 1.0.1 or newer)
already does; without the pack add this to your config:

```toml
[tool.ruff]
extend-exclude = ["scripts/harness", ".agents/hooks"]
```

Merging an older recommended config makes `ruff check .` report the harness
(about 180 findings under its rules). `wright <project> --verify` is unaffected:
it lints the harness with its own fixed rules (`E4,E7,E9,F,B`) and ignores yours.

**2. Type check fails on the harness files.** Same fix, for pyright (the python pack's config already does this):

```toml
[tool.pyright]
exclude = ["**/node_modules", "**/__pycache__", "scripts/harness", ".agents"]
```

**3. A commit hook fails because a tool is missing or "the wrong version".** Wright
ships no commit hooks. In your own, call the tool directly: no task runner, and
no version pinned in the hook. For OpenSpec, in `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: local
    hooks:
      - id: openspec
        name: OpenSpec strict validation
        entry: openspec validate --all --strict --no-interactive
        language: system
        files: ^openspec/
        pass_filenames: false
```

**4. An installed project and Wright have drifted apart.** Make the fix in Wright,
with a test, then run `wright <project> --update --dry-run` and `--update` (see
Install). Local edits are kept and listed. Do not use `--force` on a plain install
to do this: it also overwrites your `AGENTS.md` and other filled-in files.

**5. The installer skipped files you already had.** It never overwrites them. For
each one that needs merging it prints the steps. Follow them, then run
`wright <project> --verify`.

## What you get

```text
AGENTS.md                       north star (purpose, users, ranked tie-breakers), authority, trust,
                                modes, commands, load table
CLAUDE.md, GEMINI.md            @imports of AGENTS.md + host adapter (no policy)
.agents/
  core/working-rules.md         always loaded: bound → make it work → make it right; practice
  core/investigate.md, testing.md  on demand: debugging; test smells, mutation, refactoring
  core/principles.md            why the harness is shaped this way (load when changing it)
  core/verification.md          done, result vocabulary, evidence ladder, rule → enforcer
  core/engineering.md           contract and tracer first, test smells, mutation, refactor,
                                architecture (domain, boundaries, types, idempotency), swarm shape
  core/mission.md, ontology.md  project templates
  skills/                       review-defects, review-quality, review-spec, review-modularity,
                                parallel-work, harness-retro, dependency-upgrade, tech-debt
                                (+ pack skills: designer, typescript, react, dotnet, ...)
  features/*.json               one manifest per feature: paths, tests, spec, entry points, checks
  mutation.json, mutation.d/     mutation tools per language (Python built in; packs add fragments)
  ratchets/*.json               debt that may shrink, never grow: file size, untested risk,
                                type suppressions, code comments, skipped tests
                                (+ pack ratchets; one rule per file)
  swarm.json                    audit thresholds and excludes for your stack
  protected-paths, .d/          ask/deny rules for agent edits (packs add fragments)
  packs.lock.json               installed packs, their versions and the files each one owns
  hooks/guard.py                PreToolUse guard: protected paths + file leases
scripts/harness/
  check.py                      harness integrity (links, anchors, skills, budget, config, holes)
  verify.py                     --plan / --run / --status: path-selected checks, honest results,
                                each record tied to the exact revision it ran on and
                                keeping the end of any failed output
  wave.py                       plan / start / status / integrate / finish a swarm wave (resumable)
  swarm_audit.py                swarm friction ranking + GO/NO-GO placement for a fan-out
  crap.py                       --gate: edited branch-heavy modules must have a direct test
  ratchet.py                    check / --init / --tighten (loc, pattern, comments, crap metrics)
  lease.py                      claim / renew / release / who, by path or --feature
  feature_map.py                generate/check docs/generated/feature-map.md; --owner, --unclaimed
  mutate.py                     mutation testing on changed files (hollow + flip mutants)
  log.py                        per-worker action log with reasons, shared across worktrees
  worktree.py                   audit worktrees; --clean removes only merged, clean, unleased ones
  tool.py                       runs a project tool (node_modules, .venv, PATH); missing = blocked
docs/generated/feature-map.md   journey → feature → spec → entry points → tests → checks
.github/workflows/harness.yml   runs the checks on every PR
```

The always-loaded cost is 197 lines (the budget is 200): the north star, the protocol,
the working rules and one host adapter. Everything else loads on demand.

## How a swarm runs

The lead runs five commands; `wave.py` does the bookkeeping and refuses the unsafe
steps. Its state lives in the git common dir, so after a break or a context
compaction the lead resumes with `wave.py status`.

1. **`wave.py plan <features...> --tracer "<e2e test>"`.** The placement check
   returns GO only if ownership is disjoint, no worker owns a hotspot
   (size × churn × co-change coupling × untested branching × blast radius), no
   workers are coupled by co-change history, and each worker's verify is narrow.
   It lists the branch-heavy modules to **pin** first.
2. **Anchor, then `wave.py start`.** The lead commits a **tracer bullet** (the
   thinnest connected path through every layer, its end-to-end test green), the
   shared contracts and the pins. `start` refuses a dirty anchor, a red tracer or
   an unpinned risky module. Then it claims leases, creates one worktree per worker
   on branch `swarm/<worker>` and writes each brief.
3. **Workers build in parallel.** Each widens the tracer, red first, in its own
   worktree. The guard hook denies edits to another worker's files in any worktree
   (identity comes from the branch, no setup) and asks before a worker strays. The
   CRAP gate rejects edits to untested branch-heavy code; mutation testing rejects
   tests that can't fail. Done means a slice result recorded on the final commit.
4. **`wave.py integrate <worker>`, one at a time.** Refused if the worker's result
   is missing, failed or stale, if its branch touched another worker's files (a
   check that also covers hosts without hooks), or if the merge conflicts. The
   tracer reruns after each merge.
5. **`wave.py finish`.** One verify over the whole wave, `ratchet --tighten`, leases
   released, safe worktrees removed, and the combined decision log printed for the
   report.

Afterwards, `harness-retro` routes each friction point to the lowest layer:
script → check → review rule → prose.

## Packs: portable best practice per stack

The core harness says *how to work*. Packs say *how to write good code in a given
stack*, and they travel from project to project:

| Pack | What it carries |
| --- | --- |
| `design` | designer skill (north star, tokens with computed contrast, SVG boards, copy rules) and `review-usability`, which reviews a flow as your real users live it |
| `typescript` | strict config, parse-once boundaries, exhaustive unions, no floating promises, no barrels; mutation testing through Stryker |
| `react` (needs typescript) | one owner per state, derive don't sync, effects only for the outside world, test-id interactions with role assertions |
| `nextjs` (needs react) | client boundaries at the leaves, Server Actions as public endpoints, version-checked caching; hydration, E2E stability and mocking references |
| `vue` (needs typescript) | script setup + typed contracts, computed over watchers, one-writer stores, Nuxt notes |
| `dotnet` | analyzers as errors, per-domain DI and EF config, cancellation and lifetimes, TimeProvider, tests on the real composition |
| `python` | ruff + strict types, parse once, explicit errors, safe asyncio, injected clocks, pytest |
| `go` | errors, context and goroutine ownership; format, vet, test and race checks; discarded-error and test-sleep ratchets; mutation testing |
| `postgres` | expand/migrate/contract, lock-aware DDL, constraints as the last defense, idempotent writes, real-Postgres tests |
| `writing` | one skill for READMEs, ADRs, release notes and posts: draft, check claims, reader review, premortem, AI-tells |

Each pack is more than prose: a skill, recommended tool settings to merge, a
shared feature manifest with real check commands (run through `tool.py`, so a
missing tool is reported as `blocked`), stack ratchets that freeze known
anti-patterns, and a mutation tool. Every ratchet is tested against a good and a
bad sample, and every pack has routing cases in `evals.md`.

```bash
python3 install.py ../my-app --detect                  # which packs fit
python3 install.py ../my-app --pack auto               # new install with the detected packs
python3 install.py ../my-app --add-pack postgres       # add one later
python3 install.py ../my-app --update-packs            # pull improvements; local edits are kept
python3 install.py ../my-app --update                  # the harness scripts too
python3 install.py --list-packs
```

Packs only add files: checks, mutation tools and protected paths are folders of
fragments, so a pack never edits a shared file. `.agents/packs.lock.json`
records what each pack owns. An update replaces an owned file only if the
project hasn't edited it, and seed files (ratchet baselines, check commands,
design tokens) belong to the project after install. Project-specific rules go in
a project skill that builds on the pack, never in the pack's files.

### Mutation testing for Go and TypeScript

Both packs mutate only the lines changed against HEAD (`--all` for a whole file),
and a surviving mutant fails verify.

- **Go** (`scripts/harness/gomutate.py`) needs no third-party tool and never
  writes source files: mutants compile through `go test -overlay`. Only the
  file's own package tests run, each surviving mutant costs one run of them, and
  `++`, `+=` and non-boolean literals are not mutated.
- **TypeScript** (`scripts/harness/tsmutate.py`) runs Stryker from the nearest
  folder with a `stryker.config.*`. Stryker is left off until it is installed and
  configured. `.svelte` and `.vue` files are not mutated.

**This loosens one gate.** Go tests are named for behavior, so the CRAP gate also
passes a Go file whose package tests cover `thresholds.go_coverage` percent of it
(70, set in `.agents/swarm.json` when the `go` pack is installed). Delete the key
to require a test named after the module or importing it.

An existing install gets the runners with `--update`, which does not touch files
you own. To adopt the rest, add `go_coverage` to `.agents/swarm.json`, the
`go-race` check to `.agents/features/go.json`, and copy
`packs/go/mutation.json` to `.agents/mutation.d/go.json` if it is not there.
For TypeScript, copy `packs/typescript/mutation.json` to
`.agents/mutation.d/typescript.json`: an update neither rewrites an older command
nor restores a fragment that was left off.

### Design for non-designers (the `design` pack)

`--pack design` adds the `designer` skill, `scripts/design/check_design.py`
(computed token contrast, SVG board lint, copy rules), a starter `docs/design/`
(north star, tokens, copy rules, example boards), a raw-colors ratchet and a CI
workflow. Its `review-usability` skill walks a flow as the person in your
AGENTS.md north star would, under their real conditions, and reports each
problem with evidence, consequence and the smallest fix, worst harm first.

## Principles

Read [principles](template/.agents/core/principles.md) before you extend it, and
[hosts](docs/hosts.md) to verify each host's route.

## Developing Wright

```bash
python3 template/scripts/harness/check.py --template
python3 packs/design/files/scripts/design/check_design.py --root packs/design/seed --template
python3 -m unittest discover -s tests -v
uvx ruff@0.17.6 check template/scripts/harness template/.agents/hooks packs/*/files
uvx pyright@1.1.414 template/scripts/harness template/.agents/hooks packs/*/files
```

## License

MIT
