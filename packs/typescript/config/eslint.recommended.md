# Recommended lint rules (typescript pack)

Use typescript-eslint's `strictTypeChecked` (and `stylisticTypeChecked` if you
want style) with type information enabled, and make sure these are errors:

- `@typescript-eslint/no-floating-promises`, `no-misused-promises`
- `@typescript-eslint/no-explicit-any`, `no-unsafe-*` (assignment, call, member-access, return, argument)
- `@typescript-eslint/no-non-null-assertion`
- `@typescript-eslint/switch-exhaustiveness-check`
- `@typescript-eslint/consistent-type-imports`
- `import/no-cycle` (or `import-x/no-cycle`)

Turn rules on one at a time on an existing codebase; the ratchets keep the
count from growing while you pay the rest down.
