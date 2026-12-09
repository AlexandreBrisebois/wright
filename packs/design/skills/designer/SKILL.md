---
name: designer
description: Design, change or review anything a user sees or touches, including new screens and flows, UI changes, interaction states, copy, visual style, and accessibility (WCAG 2.2 AA, optional high-contrast AAA). Works design-first with checkable SVG boards and computed token contrast, so good design does not depend on taste. Use whenever a change is user-visible or the user asks for UX/UI design or critique. Not for backend-only work.
---

# Designer

The goal is design that is **trustworthy, obvious and consistent**, produced by
a process and checked by scripts, not by taste. Protect understandable outcomes
before polish.

## 1. Ground before drawing

1. Read the [north star](../../../docs/design/north-star.md): who uses this, in
   what situation, and the one feeling it should leave.
2. Read the [visual system](visual-system.md) rules and
   `docs/design/tokens.json`. Use only semantic tokens; never invent a color,
   size or spacing value.
3. Look at what already exists: the closest current screen, the shared
   components, the copy, and the [ontology](../../core/ontology.md) terms. The
   same meaning must reuse the same words, controls, save model and recovery path.
4. Write the task in one sentence: *who* wants to *do what*, and *how they know it
   worked*.

## 2. Design on boards first (new or reshaped surfaces)

Small fixes skip to step 4. For a new screen, flow or significant reshaping, draw
before coding. Board conventions are in [boards](boards.md).

- `<feature>-suite.svg` shows every state of each screen: default, loading, empty,
  error, success, long content, a 320px phone, and high contrast.
- `<feature>-journeys.svg` shows entry, decisions, handoffs, failure and recovery,
  and every exit. There must be no dead ends.
- **Design it twice:** sketch two genuinely different layouts for the key screen,
  compare them against the [usability lens](usability-lens.md), keep the one with
  fewer decisions and clearer state, and record why in one line on the board.
- Check them with `python3 scripts/design/check_design.py`, which tests tokens,
  the type floor and copy rules. Then **look at them**: open each board in a browser
  or render it, and inspect it at actual size. A board you haven't looked at is
  not reviewed.

## 3. Work back to the spec

Turn every board panel and journey edge into acceptance scenarios and tasks
against the real code owners: each state, each copy key, each accessibility
invariant (focus order, accessible names, announcements). Boards, spec and tests
change together. Never edit a board just to make a failing check pass.

## 4. Build and verify what renders

- Compose from existing components and semantic tokens. One primary action per
  surface.
- Use semantic HTML and native controls first. Give every control an accessible
  name. Keep keyboard focus visible and in a logical order.
- Verify the rendered result, not the source: tab through it, test it at 320px and
  at 200% zoom, check both contrast modes and reduced motion, and exercise every
  state. Use a browser screenshot to inspect layout; it does not prove behavior.
- Interaction tests use stable test IDs. Accessibility assertions use roles, names
  and states.

## Review mode

When asked to critique UX, apply the [usability lens](usability-lens.md) to the
selected scope only. Findings name the visible evidence, the human consequence,
and the smallest fix, with blocked tasks, lost work and misleading state first.
Separate what you observed from what you assume. Don't expand a focused review into
a redesign. Recommendations do not authorize edits.
