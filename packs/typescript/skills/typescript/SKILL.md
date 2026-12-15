---
name: typescript
description: Write or review TypeScript so the compiler, not review, catches the mistakes - strict config, parsing outside data once, discriminated unions with exhaustive checks, async without floating promises, modules without barrel choke points, and behavior tests. Use for any .ts/.tsx change or TypeScript review. Framework rules live in react, nextjs or vue; load those too when they apply.
---

# TypeScript

Read the installed version first (`typescript` in the lockfile) and the project's
`tsconfig*.json`. Use only syntax and options that version supports.

## Let the compiler do the work

- **Strict, always.** `strict`, `noUncheckedIndexedAccess`,
  `exactOptionalPropertyTypes`, `noImplicitOverride`, `noFallthroughCasesInSwitch`,
  `verbatimModuleSyntax`. The pack's recommended settings are in
  `.agents/packs/typescript/tsconfig.recommended.json`; if the project is looser,
  tighten one flag per change and fix what it finds, never the reverse.
- **No escape hatches.** No `any`, `as any`, `@ts-ignore`, `@ts-expect-error`
  without a linked reason, and no `!` non-null assertions on values that can
  really be absent. The `type-suppressions` and `ts-non-null-assertion` ratchets
  count them; new ones fail. Use `unknown` and narrow.
- **Type assertions (`as T`) are claims you can't check.** Replace them with a
  parse, a type guard, or `satisfies` when you only want to check a shape.

## Types at the boundary, trust inside

- **Parse outside data once, where it enters:** HTTP responses, request bodies,
  `localStorage`, URL params, environment, files, LLM output. Use a schema
  validator (zod, valibot, arktype or the project's choice) and get the type from
  the schema, so the type and the check can't drift.
- Inside, pass the parsed domain types. Don't re-validate in every layer, and
  don't pass raw DTOs into domain logic.
- **Generated clients** (OpenAPI, GraphQL) are the contract: regenerate, never
  hand-edit, and wrap them in one thin module per domain.

## Make illegal states unrepresentable

- Model variants as **discriminated unions** (`{ kind: "loading" } | { kind:
  "ready"; data: T } | { kind: "error"; error: E }`), not several booleans and
  optionals that can disagree.
- Make `switch` exhaustive with a `never` check in the default branch, so adding
  a variant is a compile error at every place that must handle it:

  ```ts
  default: { const unhandled: never = state; throw new Error(`unhandled ${String(unhandled)}`) }
  ```

- Prefer string-literal unions and `as const` objects over `enum`. Use branded
  types (`type UserId = string & { readonly __brand: "UserId" }`) for ids that
  must not be mixed up. Mark data `readonly` unless it must change.
- Expected failures (validation, not found, conflict) are values in the type
  (`Result`-style unions); exceptions are for the unexpected.

## Async that can't go missing

- **No floating promises.** Every promise is awaited, returned, or explicitly
  handled (`void` only with a comment saying why). Enable
  `@typescript-eslint/no-floating-promises` and `no-misused-promises`.
- Pass an `AbortSignal` through anything cancellable (fetch, long work) and
  handle aborts separately from failures.
- Run independent awaits together (`Promise.all` / `allSettled`), dependent ones
  in order. No `await` inside a loop when the iterations are independent.
- Time and randomness are inputs: inject a clock (`now: () => Date`) rather than
  calling `Date.now()` inside domain logic, so tests are deterministic.

## Modules shaped for parallel work

- **No barrel files** (`index.ts` that re-exports a folder) in application code:
  every feature edits them, they hide cycles, and they slow tools down. Import
  from the module that owns the thing. The `ts-export-star` ratchet freezes
  existing `export *`.
- One module owns one concept. Put a new feature in new files; don't append to a
  shared `utils.ts`, `types.ts` or `constants.ts`.
- No import cycles. Keep framework-free domain logic in modules that import no UI
  or I/O code.

## Tests

- Test runner: whatever the project uses (Vitest is the default assumption).
  Name tests after the module (`cart.test.ts`, or `cart.pricing.test.ts` for one
  aspect) so the CRAP gate and mutation testing find them.
- Assert results a user of the module would see; follow the test smells in
  `testing.md`. Don't mock the module under test or its own internals; fake only
  the outer boundary (network, clock, storage).
- End-to-end tests (Playwright) never sleep: no `waitForTimeout`. Wait for an
  observable state (`expect(locator).toBeVisible()`, a network response, a
  stable box). The `playwright-wait-for-timeout` ratchet freezes existing sleeps.
- **Mutation:** `python3 scripts/harness/tsmutate.py <file.ts>` runs Stryker on
  the lines you changed (`--all` for the whole file). Kill each survivor with an
  assertion, or delete the code. To turn it on, install `@stryker-mutator/core`
  and your test runner's plugin (check the scope: `mutator`), and add a
  `stryker.config.json`; ask before adding dependencies.
- **`node --test`:** use `@stryker-mutator/tap-runner` with `nodeArgs`
  `["--test-reporter=tap", "-r", "{{hookFile}}", "{{testFile}}"]`. Run the suite
  with `--test-reporter=dot` to keep passing output short, and start test Vite
  servers with `hmr:false` so parallel files don't collide on one port.
- `.svelte` and `.vue` files are not mutated.

## Review checklist

- [ ] No new `any`, assertions, suppressions or non-null `!`.
- [ ] Outside data parsed once at the boundary; types derived from the schema.
- [ ] Variants are unions with exhaustive handling.
- [ ] Every promise handled; cancellation passed through.
- [ ] No new barrel, shared catch-all module or import cycle.
- [ ] Tests named after the module, asserting behavior; no sleeps in E2E.
