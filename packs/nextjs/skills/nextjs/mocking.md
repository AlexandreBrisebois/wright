# Network mocking in E2E

- **Mock at the network boundary only:** browser-originated API requests,
  through Playwright route handlers shaped by the API contract. Never mock the
  app's own components, hooks, stores or context in E2E.
- **One route module per domain**, composed by a small root, so a feature edits
  its own mock file and doesn't append to one giant handler (a choke point for
  parallel work).
- **Fail closed:** an unhandled `/api/` request fails the test (never
  `route.continue()` to a real server by accident). Test-specific routes
  override the defaults.
- **Schema-valid payloads:** build them with the project's typed builders so a
  contract change breaks the mock at compile time, not silently at runtime.
- **Match routes by pathname** (a regex or `url.pathname` predicate), so the same
  handler works whether the API base URL is relative (local) or absolute (CI).
- **Server-side fetches** in Server Components run outside the browser, so
  `page.route()` can't intercept them: use a mock server for those, or test them
  against the real API.
- **Streams:** `route.fulfill()` ends an SSE response and the browser may
  reconnect and replay it. Test replay explicitly or use a controllable stream
  fixture.
- Mocked E2E success is not evidence the live API or database works; report it
  as mocked.
