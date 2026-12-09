# E2E stability (Playwright)

## Shared fixtures and deterministic time

- Import `test` and `expect` from the project's fixtures module, not directly from
  `@playwright/test`, so shared defaults and the unhandled-request guard apply.
- Pin the clock (Playwright's clock API or the project's helper) for anything
  date-dependent; never depend on the host's local midnight or timezone.
- Each parallel worker or worktree gets its own port and base URL through
  environment variables. Check production-build behavior in CI mode, not only
  against the dev server.

## Locators

1. **Interactions:** `page.getByTestId(...)` for every clickable or input
   control. Test ids survive copy and markup changes.
2. **Accessibility assertions:** `page.getByRole(..., { name })` to check role,
   name and state on purpose.
3. **Never:** generated CSS classes, `nth-child` paths, or text that will be
   translated.

Reuse domain helpers (sign-in, seeding, navigation) instead of repeating setup
steps in every spec.

## "Element not found"

1. Does the component render the expected test id in this state?
2. Does the mock return data the client can parse? A schema mismatch with a
   generated client can fail silently.
3. Did an earlier action fail (400, 409, 412) and render an error instead of
   navigating?

## No sleeps

Never `page.waitForTimeout`. Wait for an observable condition: a locator state
(`toBeVisible`, `toHaveText`), a specific response (`waitForResponse`), or a
stable bounding box after an animation. Web-first assertions retry for you.
