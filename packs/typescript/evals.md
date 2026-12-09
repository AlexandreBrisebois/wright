# Routing cases (typescript pack)

| Request | Load | Must not load or do |
| --- | --- | --- |
| "Add a field to the order type and handle it" | typescript | react/vue unless a component changes |
| "Fix this flaky Playwright test" | typescript (E2E rules), plus nextjs QA reference in a Next app | sleeps, retries as a fix |
| "Parse the webhook payload" | typescript (boundary parsing) | `as` casts |
| "Change the Python worker" | not typescript | the typescript pack |
