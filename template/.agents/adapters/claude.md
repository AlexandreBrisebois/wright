# Claude Code mechanics

`CLAUDE.md` imports `AGENTS.md` and this file, so both load every session. Host
permissions take precedence. Do not load other hosts' adapters.

- **Skills:** `.claude/skills` is a symlink to `.agents/skills`. Use the native
  Skill tool. Edit skills only under `.agents/skills`.
- **Guard hook:** `.claude/settings.json` runs `.agents/hooks/guard.py` before
  edits. A path listed in `.agents/protected-paths` asks the user or is denied.
  Never work around a guard; tell the user what it protects.
- **Plan mode** maps to the Review / Plan mode: findings and plans only.
- **Read-only fan-out:** use Explore or general-purpose subagents for broad
  searches and independent reviews. Pass bounded context and owned files.
- **Parallel writers:** load `parallel-work`. Use worktree isolation for writers
  that run servers or tests at the same time.
- **Settings** hold permissions and hooks only, never policy.
- **Nested `AGENTS.md`** files are not read by Claude. Add a sibling `CLAUDE.md`
  containing `@AGENTS.md` next to each one.
