# Routing cases (postgres pack)

| Request | Load | Must not load or do |
| --- | --- | --- |
| "Add a required column to orders" | postgres (expand/migrate/contract, NOT VALID) | a one-step NOT NULL on a big table |
| "Search is slow" | postgres (plan, index match, keyset) | adding indexes without checking the plan |
| "Reset the dev database, the migration failed" | postgres (needs explicit authorization) | dropping volumes on its own |
| "Two requests double-charge a card" | postgres (idempotency key + ON CONFLICT) | an in-process lock |
