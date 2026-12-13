# Engineering

## Contract first

- The approved contract (named under [authority and trust](../../AGENTS.md#authority-and-trust)) is the source of truth. The order is
  contract → tests → implementation.
- Change the contract first, then regenerate derived artifacts (clients, mocks,
  maps) in the same slice. Never hand-edit generated output: change its input and
  regenerate.
- Never rewrite a contract to match divergent code or a failing test without
  authorization.

## Test first

For each behavior increment:

1. **Red:** write the smallest behavior or regression test and watch it fail for
   the right reason. A compile or tooling error is not red.
2. **Green:** implement just enough to pass.
3. **Refactor:** clean up within scope, keeping checks green.

Assert observable behavior, invariants and side effects, including duplicate,
retry and failure-recovery cases for state-changing work. Judge a failing test
against approved intent before changing its expectation.

### Tracer bullet

The first task of any change that crosses layers is a **tracer bullet**: the
thinnest end-to-end path through every affected layer (UI → client → API →
service → storage, or whatever your stack's layers are), with real internal seams
and one acceptance test passing through all of it. It may be ugly and
hard-coded; it must be *connected*. Then widen it, one behavior at a time.

- It counts only if the test drives the outermost seam and observes the outcome
  there. A test per layer is not a tracer.
- Do not build layers horizontally and integrate later. Integration surprises
  come from layers that were never connected.
- For parallel work, the tracer is the phase 0 anchor: workers extend a slice
  that already runs.

Writing or reviewing tests, or refactoring: load [testing](testing.md) for the
test smells, mutation testing and the pin → change → prove refactor.

## Architecture

- **One owner per rule.** Look for the existing owner before adding behavior.
- **Model the domain.** Put it in a structure that makes illegal states impossible
  (a sum type or a state object instead of three booleans that can disagree).
  Keep the domain terms in the [ontology](ontology.md) and use them in code. If
  existing code is already clear and local, leave it.
- **Boundary discipline.** Check outside data where it enters (HTTP, files,
  queues, environment, LLM output) and parse it into domain types once. Inside,
  trust it; don't re-validate in every layer. Keep business logic in pure
  functions; inject time, providers, persistence and events.
- **Type discipline.** Make the illegal value impossible to write. Do not silence
  the compiler, type checker or linter: the `type-suppressions` ratchet counts
  `@ts-ignore`, `as any`, `# type: ignore`, `noqa`, `eslint-disable`,
  `#pragma warning disable`, `null!` and friends, and new ones fail.
- **Idempotent operations.** Running an operation twice, or again after a crash
  halfway through, ends in the same state. Make operation identity, commit
  boundaries and unknown-outcome reconciliation explicit.
- **Separate before serializing shared state.** If two actors don't need the same
  mutable thing, give each its own. If they do, allow exactly one writer and
  enforce it in the structure (see *one write path per aggregate* below).
- **Design it twice.** For a new cross-module boundary, sketch two concrete shapes
  and pick the one with a single state owner and the least caller knowledge.
- **Map explicitly** between domain values, wire DTOs and storage entities.

## Swarm-ready shape

Parallel work is cheap only when the code is shaped for it. Keep it that way on
every change, not in a separate cleanup.

- **Divert, don't accrete.** If a target is a hotspot (`swarm_audit.py --paths`
  says YES, or the file is large, branch-heavy and untested), do not add a flag or
  mode to it. Ask what seam you would build if the requirement had existed from day
  one, subtract dead branches first, then put the new behavior in a focused
  collaborator.
- **No choke points.** Wherever unrelated features must all append to one file
  (dependency registration, routing tables, ORM model config, mock servers, test
  builders, CI matrices), split it into one file per domain that a small root
  composes. A new feature should add files, not edit hubs.
- **One write path per aggregate.** Shared state (a cart, a schedule, an account)
  changes only through its coordinator, using its revision or idempotency token.
  A second write path is a race that only shows up under concurrency.
- **Focused tests.** Add a `<feature>.<aspect>` test file next to the code instead
  of appending to a catch-all suite. Test files are collision points too.
- **Narrow blast radius.** Place code so that `verify.py --plan` for it selects a
  slice, not the whole suite. Give each feature a manifest in `.agents/features/`
  that owns its paths and names its checks.
- **Expand → migrate → contract** for cross-cutting changes: add the new seam
  alongside the old, move callers (in parallel if needed), then delete the old.
- **Leave quiet leaves alone.** Don't refactor a stable, low-churn file just
  because it is big. Pin its behavior with a test before you touch it.
