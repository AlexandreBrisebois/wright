---
name: dependency-upgrade
description: Procedure for updating package manifests and lockfiles safely, covering baseline capture, peer-range resolution without force flags, regenerating derived clients, and validating each check independently. Use when a task bumps, adds or removes dependencies.
---

# Dependency upgrade

## Baseline

Before editing, record `git status`, the current manifest and lockfile state, and
the result of the existing format, lint and test commands, so that baseline
failures stay separate from failures the upgrade causes. List direct updates and
current resolution errors (for example `npm outdated` and `npm ls`, or the
ecosystem's equivalent).

## Resolve before writing

- Check direct and transitive peer ranges before taking a major release.
- Validate the intended set with a non-mutating dry run or a disposable worktree.
  Some "lock only" commands still write the lockfile; don't use them as a preflight.
- If the newest release has an unsatisfiable peer constraint, keep the newest
  compatible version and report the constraining package, the range, and your
  choice.
- Never use `--force`, `--legacy-peer-deps` or an automatic audit fixer unless the
  task explicitly authorizes it.

## Derived output

When a generator or its runtime changes, regenerate from the **unchanged**
approved contract and inspect the diff. Never edit the contract just to remove
drift.

## Validate

Run each required check on its own and record its
[result](../../core/verification.md#report-every-check-with-one-result). Exclude
generated output from formatters narrowly by path. Format application source
rather than ignoring it.
