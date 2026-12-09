# Routing cases (dotnet pack)

| Request | Load | Must not load or do |
| --- | --- | --- |
| "Add an endpoint to rename a list" | dotnet (thin endpoint, domain service, per-domain DI) | logic in the controller |
| "This background job sometimes throws 'a second operation was started on this context'" | dotnet (lifetimes: scope per operation) | a lock around DbContext |
| "Make the cooldown testable" | dotnet (TimeProvider) | DateTime.UtcNow |
| "Add a column to recipes" | postgres (+ dotnet for the EF mapping) | EF InMemory as proof |
