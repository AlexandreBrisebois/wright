# Design boards

Boards are SVG files under `docs/design/boards/`. They are plain text, so they
diff, review and merge like code, and `scripts/design/check_design.py` can lint
them.

## Pairs

| File                         | Shows                                                                              |
| ---------------------------- | ---------------------------------------------------------------------------------- |
| `<feature>-suite.svg`        | Each screen's states side by side: default, loading, empty, error, success, long content, 320px, high contrast |
| `<feature>-journeys.svg`     | Boxes for screens and arrows for actions: entry points, decisions, handoffs, failure → recovery, every exit |

## Conventions

- Draw at real CSS pixel size (a phone frame is 320 or 390 wide) so sizes are
  honest.
- Use only colors from `tokens.json` (any mode) and font sizes ≥ the type floor.
  The checker rejects anything else.
- Write real copy, never lorem ipsum. Copy rules apply to board text.
- Label each panel with an `id` (for example `id="cart-empty"`), so specs and
  tests can cite `cart-suite.svg#cart-empty`.
- Note the decision on the board in one line: "Chose B: one primary action,
  state visible without scrolling."
- Keep a board in step with the code it describes. When a UX tweak lands
  mid-implementation, update the board, spec and tests in the same change.

## Looking at a board

Open it in a browser (or render it to PNG) and inspect it at 100%. Check the
reading order, the single primary action per panel, crowding at 320px, and whether
each state is distinguishable without reading every word.
