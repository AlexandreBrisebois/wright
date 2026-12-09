---
name: nextjs
description: Build or review Next.js (App Router) features - server and client component boundaries, data fetching and caching checked against the installed version, Server Actions and route handlers as public endpoints, environment exposure, typed routes - and diagnose Next.js test failures, hydration mismatches and E2E flakiness with the QA references. Use for any change under a Next.js app. React and TypeScript rules are in their own skills.
---

# Next.js

## 0. Read the installed version, then its docs

Find `next` in the lockfile. Caching defaults, request APIs and config keys
change between majors, so never rely on memory: read the installed version's
documentation for the boundary you are changing. Recent versions ship their
docs inside the package (`node_modules/next/dist/docs/`); read only the guide
you need. If a `AGENTS.md` in the app folder is managed by `next dev`, keep its
generated block intact.

## 1. Server and client boundaries

- Components are **Server Components by default**. Add `'use client'` at the
  **leaves** that need state, effects, event handlers or browser APIs, not at the
  page or layout. A client page pulls its whole subtree to the browser; the
  `next-client-page` ratchet freezes existing client pages and layouts.
- Never import server-only code (database, secrets, server SDKs) into a client
  module. Mark server modules with `import "server-only"` so a mistake fails the
  build.
- Pass only serializable props from server to client components. Pass server
  components into client components as `children` instead of importing them.
- Keep route-private components in the route's `_components/` folder; shared ones
  in one place the project chose. Don't import across route folders.

## 2. Data, caching and freshness

- Fetch on the server where you can, close to where the data is used; let the
  framework dedupe. Decide caching **explicitly** for each fetch or route
  (cached, revalidated on an interval, revalidated by tag, or dynamic) and check
  the installed version's default rather than assuming one.
- After a mutation, revalidate exactly what changed (tag or path), not the whole
  site.
- Client-side live data (polling, SSE) follows the react skill: one cache,
  stale responses never win, reconnect by re-reading the authoritative state.

## 3. Server Actions and route handlers are public endpoints

Anyone can call them directly, whatever the UI shows.

- **Validate input** with a schema (typescript skill: parse at the boundary).
- **Check authentication and authorization inside the action or handler** every
  time; a hidden button is not access control.
- Return typed results for expected failures; don't leak stack traces or
  internals.
- Make them idempotent where a retry or double-submit is possible.

## 4. Configuration and environment

- Only variables prefixed `NEXT_PUBLIC_` reach the browser, and they are
  inlined at build time. Never put a secret behind that prefix. Read and validate
  environment variables once, in one module.
- If `typedRoutes` is on, build links from the typed route helpers or constants,
  never string-concatenated paths.
- Images through `next/image` with explicit sizes; fonts through `next/font`;
  metadata through the metadata API, not hand-written `<head>` tags.

## 5. Tests

- **Unit/component** (Vitest + Testing Library): logic and synchronous component
  behavior. Async Server Components are covered by E2E, not unit tests.
- **E2E** (Playwright): navigation, browser and network integration. Follow
  [E2E stability](e2e-stability.md) and [network mocking](mocking.md).
- **Hydration problems:** follow [hydration](hydration.md) before changing code.

## 6. Diagnosing a failure

1. Reproduce first: run the single failing test; repeat a flaky one
   (`--repeat-each=20`) until it fails reliably. Check the server, port and
   environment before blaming the code.
2. Read the trace (`trace: 'retain-on-failure'`), console and network log.
3. Decide which kind it is: locator, data/mock, hydration, contract mismatch, or
   environment. Load only the matching reference.
4. Write a regression from the approved intent, then make the smallest fix. A
   failing test alone doesn't tell you whether the test or the product is wrong.

## Review checklist

- [ ] `'use client'` only at leaves; no server-only import reachable from a client module.
- [ ] Caching decided explicitly and checked against the installed version.
- [ ] Every Server Action and route handler validates input and checks authorization.
- [ ] No secret behind `NEXT_PUBLIC_`; env read and validated once.
- [ ] E2E waits on observable state, mocks only the network, and fails on unhandled calls.
