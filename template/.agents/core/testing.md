# Testing

Load when writing or reviewing tests, or refactoring. The red → green → refactor
cycle and the tracer bullet live in [engineering](engineering.md#test-first).

## Test smells

Reject these in your own tests and in review. Each example is a test that passes
whether or not the code is right.

**Tautological:** the expected value recomputes the production logic, so a
wrong formula passes.

```python
# smell: same formula on both sides
assert total(cart) == sum(i.price * i.qty for i in cart.items) * (1 - cart.discount)
# fix: a known example worked out by hand
assert total(Cart([Item(price=10, qty=2)], discount=0.5)) == 10
```

**Side-channel:** the test bypasses the public seam that already exposes the
outcome, so it can't catch a broken seam.

```python
# smell: call the API, then peek into the database
client.post("/orders", json=order); assert db.query(Order).count() == 1
# fix: observe through the seam the user relies on
created = client.post("/orders", json=order).json()
assert client.get(f"/orders/{created['id']}").json()["status"] == "pending"
```

**Empty-return fake:** it would still pass if the target returned empty data or
a stub, or it only asserts that a mock was called.

```ts
// smell: passes even if search() returns []
expect(Array.isArray(await search("soup"))).toBe(true)
// fix: assert the specific result that proves the behavior
expect((await search("soup")).map(r => r.title)).toEqual(["Tomato soup"])
```

If an honest unit test at an internal layer is impractical, delete the fake and
assert through the real public seam instead.

The one-line test for all three: **if the test would still pass when every
function returned nothing, throw it out.** `mutate.py` runs exactly that check on
changed Python files: its *hollow* mutant replaces each function body with
`return None`, and a test that survives it is tautological, side-channel, or never
calls the code.

## Kill the survivors

Mutation testing makes small deliberate bugs (a flipped comparison, `and` for
`or`, a hollowed function) and runs the file's direct tests against each one.
`verify.py` runs it on changed files only, so a swarm slice stays fast.

- **Cover the uncovered.** A changed file with no direct test fails outright.
- **Kill the survivors.** For each surviving mutant, add the assertion that it
  breaks: usually a boundary value, the other side of a branch, or the actual
  returned value instead of its type.
- **Delete dead code.** If no behavior anyone needs changes when the mutant
  survives, the code is dead. Remove it rather than write a test for it.

Python works out of the box. For other languages, add the project's tool to
`.agents/mutation.json` (Stryker, Stryker.NET, mutmut, PIT, cargo-mutants and
gremlins are listed as examples).

## Refactor: pin, change, prove

Branch-heavy code with no direct test is a **CRAP risk**: refactors there break
silently. Refactor in three steps:

1. **Pin** what the code does with a direct test (named after the module, or
   importing it), passing against the current code.
2. **Change** the structure, with no behavior change in the same step.
3. **Prove** the behavior did not change: the pinning test still passes, and
   mutation testing on the file still kills its mutants.

`crap.py --gate` enforces step 1 on every change through `verify.py`, and the
`crap-risk` ratchet stops new untested risky modules from appearing.
