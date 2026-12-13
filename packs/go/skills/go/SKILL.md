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
