# Gemini CLI mechanics

`GEMINI.md` imports `AGENTS.md` and this file. Platform permissions take
precedence. Do not load other hosts' adapters.

- **Skills:** if skills are not discovered natively, read
  `.agents/skills/README.md` and load the matching `SKILL.md` by path.
- **Guard:** no hook is wired for Gemini. Before editing, check
  `.agents/protected-paths` yourself. CI enforces the same list.
- **Search:** if `rg` is missing from the sandbox `PATH`, use `git grep`.
- **Delegation:** use subagents only when authorized; pass bounded context and
  owned files.
