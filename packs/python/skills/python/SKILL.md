---
name: python
description: Write or review Python - project tooling (uv, ruff, pyright or mypy strict), full type annotations with no Any leaks, parsing outside data once into dataclasses or pydantic models, Literal and enum unions with exhaustive match, explicit exceptions, context-managed resources, asyncio without blocking calls, injected time, FastAPI routes as thin edges, and pytest tests that pin behavior. Use for any .py change or Python review.
---

# Python

Read `requires-python` (pyproject) or `.python-version` first and use only syntax
that version supports. Use the project's tools; if it has none, prefer `uv` for
environments and locking, `ruff` for lint and format, and `pyright` (or `mypy
--strict`) for types. Recommended settings are in
`.agents/packs/python/pyproject.recommended.toml`.

## Types the checker can trust

- Annotate every function signature and public attribute. No `Any` leaking
  into domain code; use `object` and narrow, or a `Protocol` for "anything with
  these methods".
- No `# type: ignore` or `cast()` to quiet the checker (the `type-suppressions`
  ratchet counts ignores). If a library is untyped, wrap it once in a typed
  adapter.
- Model variants as `Literal` or `Enum` values and handle them with `match`
  plus `assert_never` in the default case, so a new variant is a type error
  everywhere it isn't handled.
- Domain values are `@dataclass(frozen=True, slots=True)` (or attrs); make illegal
  states unrepresentable instead of validating flags everywhere.

## Boundaries: parse once

- Outside data (HTTP bodies, files, env, queues, LLM output) is parsed once
  where it enters, with pydantic or the project's validator, into domain types.
  Inside, pass those types; don't re-validate or pass raw dicts around.
- Configuration is read and validated once at startup (pydantic-settings or a
  typed loader); missing configuration fails at boot.
- Keep business logic in pure functions and plain classes that import no
  framework, database or HTTP code. Frameworks and I/O live at the edges.

## Errors and resources

- Catch specific exceptions only. No bare `except:` and no `except ...: pass`
  (ratchets `py-bare-except`, `py-except-pass`): a swallowed error is a bug report
  you will never see. Re-raise with `raise NewError(...) from exc` to keep the
  cause.
- Expected outcomes (not found, invalid) can be return values; exceptions are
  for the unexpected. Define a small exception hierarchy per package.
- Files, connections, locks and temporary state use `with` / `async with`.

## Time, randomness, globals

- Never call `datetime.now()`/`utcnow()` in domain code: take a clock
  (`Callable[[], datetime]`) or a `now` argument, and use timezone-aware
  datetimes (`datetime.now(UTC)` at the edge). The `py-naive-datetime` ratchet
  freezes existing naive calls.
- Seed or inject randomness. No module-level mutable state that two callers can
  change; pass dependencies in.

## asyncio

- No blocking calls inside `async def` (`time.sleep`, `requests`, synchronous
  DB drivers, heavy CPU): use the async library or `asyncio.to_thread`.
- Structure concurrency with `asyncio.TaskGroup` (3.11+) or `gather`, with
  timeouts (`asyncio.timeout`). Never create a task without keeping a reference
  and handling its exception.
- Let `CancelledError` propagate; don't swallow it in a broad `except`.

## FastAPI and web edges (when used)

- Routes are thin: parse (pydantic models), call a service, return a response
  model. Dependencies through `Depends`, startup and shutdown through `lifespan`.
- Validate and authorize in every route; a hidden UI control is not access
  control.

## Modules shaped for parallel work

- One module per concept; a new feature adds modules instead of appending to
  `utils.py`, `models.py` or a giant `routes.py`. Split catch-all modules into a
  package with one file per domain.
- Avoid wildcard imports and import-time side effects.

## Tests (pytest)

- Name the test after the module (`tests/billing/test_invoice.py` for
  `billing/invoice.py`) or import it by path, so the CRAP gate and the built-in
  mutation testing find the direct tests.
- Assert results a caller would see; parametrize the boundary cases; use
  `tmp_path` for files and an injected clock for time. Don't mock the module
  under test or its internals; fake only outer boundaries.
- Property tests (`hypothesis`) for parsers, serializers and pure rules with
  many inputs.
- `python3 scripts/harness/mutate.py <file>` hollows and flips the changed code;
  survivors mean a test can't fail or code nobody needs.

## Review checklist

- [ ] Fully annotated; no new Any, cast or type: ignore.
- [ ] Outside data parsed once; config validated at startup; logic free of I/O.
- [ ] Specific exceptions, chained with from; nothing swallowed.
- [ ] No naive or direct clock reads in domain code.
- [ ] No blocking calls in async code; tasks owned and time-limited.
- [ ] Tests named after the module, asserting behavior; mutants killed.
