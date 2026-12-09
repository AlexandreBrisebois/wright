---
name: vue
description: Write or review Vue 3 code - single-file components with script setup and TypeScript, typed props, emits and v-model, computed instead of watchers for derived values, Pinia stores with one writer, composables, reactivity pitfalls, accessible templates and Vue Test Utils or Testing Library tests; Nuxt server and client notes where Nuxt is used. Use for any .vue, composable or store change. TypeScript rules live in typescript.
---

# Vue

Read the installed `vue` (and `pinia`, `nuxt`) versions first. Start from the
affected component, its store or composable, and its existing tests.

## Components

- **`<script setup lang="ts">`** for new components. The Options API stays only
  in code you aren't changing; the `vue-options-api` ratchet freezes it.
- **Type the contract:** `defineProps<{...}>()`, `defineEmits<{...}>()`, and
  `defineModel<T>()` for v-model (3.4+). Props are read-only; to change a value,
  emit or use the model.
- One component, one job. A component file that keeps growing is a hotspot for
  parallel work: extract children or composables by responsibility.
- Templates stay declarative: move logic longer than a short expression into a
  `computed` or a function.

## Reactivity

- **Derive with `computed`**, never with a `watch` that writes another ref. A
  watcher is for side effects (fetch, storage, an external widget), and it cleans
  up (`onWatcherCleanup` or the `onCleanup` argument).
- Destructuring a `reactive` object or a store loses reactivity: use `toRefs`, or
  `storeToRefs` for Pinia state and getters (actions destructure fine).
- Prefer `ref` for state; use `shallowRef` for large immutable data you replace
  wholesale. Don't make class instances or third-party objects deeply reactive
  (`markRaw`).
- Async work in a watcher or composable must ignore stale results (compare a
  request id, or abort the previous request).

## State: one writer

- Pinia stores own shared state; **only the store's actions write it**.
  Components and composables call actions, never assign store state directly
  from outside.
- One store per domain, in its own file, so features don't edit one shared store.
- Server data: one cache (the project's query library or a store), invalidated
  after mutations. An older response must never overwrite newer state.

## Composables

- Name them `useX`, accept refs or getters (`MaybeRefOrGetter` with `toValue`),
  return refs (not a reactive object), and clean up what they start when the
  owning scope ends.
- Keep framework-free domain logic in plain TypeScript modules that composables
  call, so it can be unit-tested without mounting anything.

## Templates

- `v-for` always has a stable `:key` from the item's identity, never the index on
  lists that change (`vue-index-key` ratchet).
- Never put `v-if` and `v-for` on the same element; filter in a `computed`.
- `v-html` only with sanitized HTML from a trusted sanitizer (`vue-v-html`
  ratchet counts them).
- Accessible by default: real `button`/`a`/`label`/`input` elements, labels on
  every input, names on icon-only buttons, focus moved into and out of dialogs.
  Load `designer` for visual work if the design pack is installed.

## Nuxt (when present)

- Know where code runs: server, client, or both. Browser APIs only in
  `onMounted` or `<ClientOnly>`. Fetch with `useFetch`/`useAsyncData` so server
  and client don't fetch twice and hydration matches.
- Server routes (`server/api`) are public endpoints: validate input and check
  authorization in each one. Only `runtimeConfig.public` reaches the browser.

## Tests

- Vitest with Vue Test Utils or Testing Library. **Interact by `data-testid`,
  assert accessibility by role and name.** Await DOM updates (`await nextTick()`,
  `findBy...`, `flushPromises`) instead of sleeping.
- Mount the real component with a real (testing) Pinia; fake only the network
  and the clock. Don't test private methods or internal refs.
- Name tests after the component or composable (`SavedList.test.ts`,
  `useCart.test.ts`) so the CRAP gate and mutation testing find them.

## Review checklist

- [ ] script setup + typed props, emits, model.
- [ ] Derived values are computed; watchers only for side effects, with cleanup.
- [ ] No lost reactivity from destructuring; stale async results ignored.
- [ ] Store state written only by its actions.
- [ ] Stable keys, no v-if with v-for, no unsanitized v-html.
- [ ] Tests interact by test id, assert by role and name, and await updates.
