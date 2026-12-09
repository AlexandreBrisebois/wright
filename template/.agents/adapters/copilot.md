# GitHub Copilot mechanics

The native route is `.github/copilot-instructions.md`; the Copilot coding agent
also reads `AGENTS.md`. Whether either file actually loads depends on the mode.

- **Inline completion:** work from the current file and nearby patterns. If the
  needed contract or cross-file context is missing, say so instead of guessing.
  A suggestion is not an executed change or a check result.
- **Agent mode:** use only the tools the session exposes. Check
  `.agents/protected-paths` before editing. Load skills by path from
  `.agents/skills/README.md`.
