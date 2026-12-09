# Codex mechanics

Codex reads `AGENTS.md` natively, including nested `AGENTS.md` files for subtree
rules, which apply under the shared authority order. Host permissions take
precedence. Do not load other hosts' adapters.

- **Skills:** if this Codex version does not list `.agents/skills` natively, read
  `.agents/skills/README.md` and load the matching `SKILL.md` by path.
- **Guard:** no hook is wired for Codex. Before editing, check
  `.agents/protected-paths` yourself. CI enforces the same list.
- **Delegation:** use native sub-agents only when authorized; otherwise work
  sequentially and say so when that matters.
