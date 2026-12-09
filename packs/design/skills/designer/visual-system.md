# Visual system rules

Universal rules. Project values (colors, fonts, radii) live in
`docs/design/tokens.json`, and `scripts/design/check_design.py` enforces what it
can.

## Color is semantic and measured

- Components use **role tokens** (`ink-body`, `ink-muted`, `primary-fill`,
  `on-primary`, `danger-ink`, `line`, `icon`), never raw hex values or palette
  stops. A raw color in UI source is a ratchet violation.
- Every foreground/background pair used in the UI is declared in `tokens.json`
  `pairs`, and its contrast is **computed**:

  | Mode               | Normal text | Large text (≥24px, or ≥18.67px bold) | Non-text (icons, input borders, focus) |
  | ------------------ | ----------- | ------------------------------------ | -------------------------------------- |
  | Standard (AA)      | 4.5:1       | 3:1                                  | 3:1                                    |
  | High contrast (AAA)| 7:1         | 4.5:1                                | 4.5:1                                  |

- Hues differ in lightness: never assume that white text works on every brand
  color. Mid-tone fills (yellows, light greens) usually need dark ink or a tonal
  background instead.
- Never use color alone to carry meaning. Pair it with text, an icon or a shape.
- On translucent or photo backgrounds, measure the contrast that actually renders.
  Keep translucency rare, and make it opaque in high-contrast mode.

## Type, space and size

- One or two typefaces. A modular type scale. **No text below 12px**, including
  badges and metadata.
- A spacing scale in steps of 4 or 8. Use generous padding over borders. Group
  related things by proximity.
- **Touch targets at least 48×48 CSS px**; pad the hit area of small icons.
- Layouts reflow at **320px wide and 200% zoom** in every supported language, with
  no horizontal scroll. Expect about 30% text growth in translation, and let
  labels wrap instead of fixing heights.

## Hierarchy and actions

- **One primary action per surface.** Secondary actions are outlined or text
  buttons. Never put two equal-weight solid buttons side by side.
- No redundant chrome: drop status pills or banners that repeat what is already
  visible.
- A green "success" color means status; don't use it for ordinary buttons. A red
  "danger" color means destructive; don't use it for emphasis.
- Full-screen overlays have a single close affordance (top-right ×), with no
  competing back button.

## Focus, motion and stability

- Use a visible `:focus-visible` outline (≥2px, offset, ≥3:1 against its
  surroundings) on every control, and never remove one without a replacement.
- Motion explains a change. Transitions are ≤150ms, use `transform` and
  `opacity`, and respect `prefers-reduced-motion`. No decorative staggering.
- Async updates must never shift controls under a finger. Reserve space, and keep
  button sizes stable while busy (`aria-busy`).

## Defaults when unsure

Pick the existing component. Then pick the quieter option: fewer colors, fewer
borders, fewer words, one clear next step. Consistency beats cleverness.
