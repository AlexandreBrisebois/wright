---
name: dotnet
description: Write or review C# and ASP.NET Core backend code - analyzers and nullable as errors, thin endpoints over vertical services, one DI module per domain, async with cancellation and no sync-over-async, correct DbContext and HttpClient lifetimes, injected time, validated options, problem details, structured logging, and tests that reuse the production composition and swap only outer ports. Use for any C# change. Database schema and SQL work is in postgres (if installed).
---

# .NET

Read `global.json`, `Directory.Build.props` and the affected `.csproj` first: the
SDK and target framework decide which APIs exist. Check the official docs for that
version before using anything new or in preview. Start at the affected endpoint or
service and its existing tests.

## Let the build defend the code

Every project builds with `Nullable` enabled, `TreatWarningsAsErrors`,
`EnableNETAnalyzers`, `AnalysisLevel` set to latest, and
`EnforceCodeStyleInBuild`. The pack's recommended settings are in
`.agents/packs/dotnet/Directory.Build.props.recommended`; tighten an existing
solution one setting per change. Never silence a warning with `#pragma` or `!`;
fix the type (the `type-suppressions` ratchet counts both).

## Shape: thin edges, vertical services, per-domain wiring

- **Endpoints and controllers are thin:** bind, validate, call one service,
  map the result. Business rules live in services grouped by domain
  (`Services/<Domain>/`), and pure rules in plain classes that need no DI.
- **One DI module per domain:** an `Add<Domain>Services(this IServiceCollection)`
  extension in its own file, used by both `Program.cs` and the test host. A
  single giant registration file is a choke point every feature edits.
- **One EF configuration per entity** (`IEntityTypeConfiguration<T>`), not one
  growing `OnModelCreating`.
- Keep constructors to about **5–6 required dependencies**. More means the
  service has more than one job: split it rather than adding another parameter.
  Never add optional `= null` constructor parameters just so tests can skip them.
- Don't add an interface for every class. Add one at a real seam (an outer port:
  clock, external API, storage, message bus) or when there are two
  implementations.
- Shared aggregates that can be written concurrently get **one write path**: a
  coordinator or a single service method that applies the revision or
  idempotency check.

## Async, cancellation and lifetimes

- `async` all the way: **no `.Result`, `.Wait()` or `GetAwaiter().GetResult()`**
  (`dotnet-sync-over-async` ratchet), and no `async void` outside event handlers
  (`dotnet-async-void`).
- Pass the request's `CancellationToken` through every I/O call. Distinguish the
  caller cancelling from a timeout or a retryable failure; don't turn every
  cancellation into a fallback.
- **DbContext is scoped and not thread-safe:** never capture it in a singleton,
  never share one across concurrent operations. Background work creates a scope
  per operation (`IServiceScopeFactory.CreateAsyncScope`).
- Outbound HTTP through `IHttpClientFactory` (named or typed clients), never
  `new HttpClient()` per call (`dotnet-new-httpclient` ratchet).
- Work that must survive the request goes to a hosted service or queue, after
  commit; never fire-and-forget a task that touches request-scoped services.

## Time, configuration, errors, logging

- **Inject time:** `TimeProvider` (or the project's clock), never
  `DateTime.Now`, `UtcNow` or `Today` in application code
  (`dotnet-datetime-now` ratchet). Store instants as UTC; convert at the edge.
- Options bind to typed classes validated at startup (`ValidateDataAnnotations`
  or a validator, plus `ValidateOnStart`), so bad configuration fails at boot,
  not on first use.
- Errors leave as RFC 7807 problem details with a stable shape; expected
  outcomes (not found, conflict, validation) are typed results, not exceptions
  used for control flow.
- Log with message templates and named properties
  (`logger.LogInformation("Saved {RecipeId}", id)`), never string interpolation,
  and never secrets. Logs are often the only observability: correlate them with
  the request or operation id.
- DTOs are `record`s, immutable, mapped explicitly to and from domain types and
  entities. Don't expose entities over the API.

## Tests

- **Integration tests reuse the production composition:** a
  `WebApplicationFactory` host that calls the same `Add<Domain>Services`
  modules and swaps only outer ports (clock, external APIs, AI providers,
  storage). If tests wire things differently from `Program.cs`, they test a
  different application.
- **EF InMemory is not a database.** It can't prove constraints, transactions,
  raw SQL or query translation. Use the real database (Testcontainers or a
  disposable instance) when behavior depends on it, and report those tests as
  blocked when no database is available. Check executed versus skipped counts.
- Pass a fake `TimeProvider` for deterministic time.
- Put new tests in focused files per domain and aspect
  (`Services/Orders/OrderPricingTests.cs`), named after the class they pin, not
  appended to a catch-all suite. Assert results and persisted effects, not call
  counts on internal mocks.
- Mutation testing: Stryker.NET through `.agents/mutation.d/dotnet.json`
  (`dotnet tool install dotnet-stryker`); without it the check reports blocked.

## Review checklist

- [ ] Builds clean with analyzers and nullable as errors; no new suppressions.
- [ ] Endpoint thin; rules in a domain service; DI and EF config in per-domain files.
- [ ] No sync-over-async, no async void, cancellation passed through.
- [ ] No captured or shared DbContext; HttpClient from the factory.
- [ ] Time injected; options validated at startup; problem details; template logging.
- [ ] Tests reuse the real composition, swap only outer ports, and use a real DB where it matters.
