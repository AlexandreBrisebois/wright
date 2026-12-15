---
name: go
description: Go conventions for errors, context, goroutines, interfaces and tests. Use when writing or reviewing Go. Not for harness scripts or other languages.
---

# Go

- **Errors:** handle or return each one, wrapped with what was being done
  (`fmt.Errorf("open store: %w", err)`). Never assign an error to `_`. Compare
  with `errors.Is` and `errors.As`, not strings.
- **Context:** first parameter, never stored in a struct, honored by every loop
  and blocking call.
- **Goroutines:** whoever starts one knows how it stops and waits for it. No
  fire-and-forget in request paths.
- **Interfaces:** declare them where they are consumed, as small as the caller
  needs. Return concrete types.
- **Time:** inject a clock where behavior depends on it; no sleeps in tests.
- **Tests:** table tests through the exported seam; assert results, not calls. Run
  `go test -race` when a change touches shared state.
- **Slow tests:** lower slow settings (password hash cost, poll intervals) once
  in `TestMain`, and pin the shipped values in a test. Seed large fixtures in
  batches so they stay inside production deadlines under `-race`. Take an
  expected date from the data under test, not from `time.Now()`.
- **Mutation:** `python3 scripts/harness/gomutate.py <file.go>` mutates the lines
  you changed. Kill each survivor with an assertion, or delete the code. Use
  `--all` to audit a whole file; each surviving mutant costs one package test run.
