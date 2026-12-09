# Shared review context

Loaded by every `review-*` skill. A review produces findings, never edits.

## Establish the subject

State the mode, the exact base (and head) SHA, the intent being reviewed, the
included paths and the exclusions. If ownership of dirty files is ambiguous, say so
before rating; never attribute all dirty work to this task.

- **Working tree (default):** resolve `BASE` once (`HEAD` if not given). Read
  `git status --short`, `git diff BASE --`, and every untracked file from
  `git ls-files --others --exclude-standard` in full.
- **Commit range:** read `git diff BASE HEAD --`. Read files that are not checked
  out with `git show HEAD:<path>`.

Read the whole patch, then trace unchanged callers and dependencies. Judge the
final net change against approved intent. Problems that already existed are out of
scope unless this change makes them worse.

## Read-only boundary

Use read-only git, source and audit commands only. Do not install, generate,
build, test, format, stage, stash, reset, switch branches or commit. Report checks
as `not-run`. A review with material coverage gaps cannot give an unqualified clean
result.
