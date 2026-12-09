# Hydration mismatches and interaction readiness

Separate two different problems before choosing a fix: a **hydration mismatch**
(the server HTML differs from the first client render) and an **interaction that
runs before the app is ready** (handlers not attached or a store not
initialized).

## Mismatched output

Make the server render and the first client render identical:

- Compare locale and timezone formatting, invalid HTML nesting (a `div` in a `p`,
  nested `a` or `button`), initial data and persisted state.
- `Date.now()`, `Math.random()` and generated ids differ between the two renders;
  pass them in from the server or use `useId`. `window` and `localStorage` exist
  only in the browser. A Client Component is still prerendered on the server.
- Use an effect only for intended post-hydration browser synchronization, with a
  stable first render (for example, render a placeholder, then the browser value).
- Disable prerendering only for a component that is genuinely browser-only:
  `next/dynamic` with `ssr: false`, declared inside a Client Component. It is not
  a cure for mismatched data or markup. `suppressHydrationWarning` is for a single
  unavoidable text difference (like a timestamp), never a blanket fix.

## Interaction readiness

A visible, enabled button doesn't prove its handler is attached or its store is
initialized. In tests, wait for the app's real readiness signal (the state the
handler needs, a loaded marker the app already exposes), then act, then assert
the observable result. Avoid sleeps, invented hydration markers and blanket `act`
wrappers; find the unfinished work instead.
