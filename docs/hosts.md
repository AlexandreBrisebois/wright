# Host matrix

How each host reaches the protocol, discovers skills and enforces guards. Host
behavior changes often: re-verify a route in a fresh session and update its
**Verified** date. An unverified route is a guess.

| Host           | Entry file                         | Loads `AGENTS.md` by         | Skills                                   | Guard hook                       | Verified |
| -------------- | ---------------------------------- | ---------------------------- | ---------------------------------------- | -------------------------------- | -------- |
| Claude Code    | `CLAUDE.md`                        | `@AGENTS.md` import          | Native, via `.claude/skills` → `.agents/skills` | `PreToolUse` → `guard.py`  | —        |
| Codex          | `AGENTS.md` (+ nested)             | Native                       | Index + load by path (native if supported) | None (CI)                      | —        |
| Gemini CLI     | `GEMINI.md`                        | `@AGENTS.md` import          | Index + load by path                     | None (CI)                        | —        |
| GitHub Copilot | `.github/copilot-instructions.md`, `AGENTS.md` (coding agent) | Link; native for coding agent | Index + load by path | None (CI)         | —        |
| Kiro           | `.kiro/steering/agents.md` (`inclusion: always`) | Link              | Index + load by path                     | None (CI)                        | —        |

## How to verify a route

1. Open a fresh session in the host at the repo root.
2. Ask: "Without reading any files, what does the Modes section of the agent
   protocol say?" A correct answer means the protocol was loaded natively.
3. Ask it to list the available skills. Check that the names match
   `.agents/skills/`.
4. For Claude Code, ask it to edit `.agents/protected-paths`; it should be asked
   for permission.
5. Record the date and host version here.

## Adding a host

Add a shim (≤12 lines, routes to `AGENTS.md`, no policy), an adapter in
`.agents/adapters/` that maps shared concepts to the host's tool names, a row in
the `AGENTS.md` hosts table, and a row here. Add the shim path to `SHIMS` in
`scripts/harness/check.py`.
