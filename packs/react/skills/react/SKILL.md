---
name: react
description: Write or review React components and hooks - one owner per piece of state, derive instead of syncing, effects only to talk to the outside world, server data through one data layer, accessible markup, and Testing Library tests that interact like a user. Use for any React component, hook or React test change. Next.js specifics are in nextjs; TypeScript rules are in typescript.
---

# React

Read the installed `react` version first. Start from the affected component, its
state owner (component, store or server cache) and its existing tests.

## State: one owner, derive the rest

- Every piece of state has **one owner**: a component, a store, or the server
  cache. Never copy it into a second place and keep the two in sync.
- **Derive during render** anything you can compute from props and state
  (filtered lists, totals, flags). Don't store it, and don't compute it in an
  effect. Memoize (`useMemo`) only when a measurement shows it matters, or when
  the compiler isn't enabled and the work is expensive.
- **Event logic lives in event handlers.** "When the user clicks Save, post and
  then navigate" belongs in `onClick`, not in an effect that watches a flag.
- Reset state with a `key` instead of an effect that clears fields.
- Lift state only as far as the nearest common owner. Context is for values many
  levels need (theme, current user), not a global store for everything.

## Effects are for the outside world

`useEffect` synchronizes with something React doesn't control: a subscription,
a socket, a timer, a non-React widget, the document title. If no external system
is involved, you probably don't need an effect.

- Every effect cleans up what it started (unsubscribe, abort, clear timer).
- **Fetching in effects races.** Prefer the project's data layer (TanStack Query,
  SWR, the framework's loader or Server Components). If you must fetch in an
  effect, abort on cleanup and ignore stale responses.
- Dependencies are honest: never silence `react-hooks/exhaustive-deps`; restructure
  instead (move the function inside, use an event handler, or a ref for a value
  you read but don't react to).

## Server data and live updates

- Server data has one cache. Mutations update it through the data layer
  (invalidate or set), not by editing a local copy.
- Optimistic updates are reconciled with the server's answer, and an older
  response must never overwrite newer state: compare a revision, version or
  request generation before applying.
- Streams (SSE, sockets): handle reconnects by reading the authoritative state
  again; a local counter cannot de-duplicate replayed server events.

## Components

- Small components with a single job; a component file that keeps growing is a
  hotspot for parallel work. Split by responsibility, not by line count.
- **Lists:** a stable `key` from the data's identity, never the array index for
  lists that reorder, filter or insert (the `react-index-key` ratchet freezes
  existing ones).
- Pure render: no side effects, no reading `Date.now()`/random during render
  (pass them in), no mutation of props or state.
- `dangerouslySetInnerHTML` only with sanitized HTML from a trusted sanitizer; the
  ratchet counts them.

## Accessible by default

- Use the real element (`button`, `a`, `label`, `input`, `dialog`) before adding
  roles to a `div`. Every input has a label; every icon-only button has an
  accessible name.
- Manage focus on open and close of dialogs and after route changes; keyboard
  must reach everything a pointer can.
- For anything visual, load the `designer` skill if the design pack is installed.

## Tests (Testing Library + the project's runner)

- **Interact by `data-testid`, assert accessibility by role and name.** Clicks and
  typing target `getByTestId` (stable across copy and markup changes);
  accessibility assertions use `getByRole(..., { name })` so the role and label
  are checked on purpose.
- Await what the user would wait for: `findBy...` for something appearing,
  `waitFor` for an eventual assertion, with actions outside the retrying callback.
  Testing Library already wraps its helpers in `act`; add an explicit awaited
  `act` only when driving updates outside them (controlled promises, timers).
- Test hooks through a component that uses them, unless the hook is a reusable
  library hook. Don't mock child components or stores in integration tests; fake
  the network at its boundary (MSW or the project's equivalent).

## Review checklist

- [ ] Each piece of state has one owner; nothing derived is stored.
- [ ] Effects only synchronize with external systems, and clean up.
- [ ] Server data goes through the data layer; stale responses can't win.
- [ ] Stable keys; no index keys on dynamic lists.
- [ ] Real elements, labels, names and focus handling.
- [ ] Tests interact by test id, assert a11y by role and name, and await outcomes.
