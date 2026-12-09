# Routing cases (nextjs pack)

| Request | Load | Must not load or do |
| --- | --- | --- |
| "Add a save button to the recipe page" | nextjs + react (client leaf) | 'use client' on the page |
| "Text content does not match server-rendered HTML" | nextjs hydration.md | ssr:false as the first fix |
| "This Playwright test is flaky in CI" | nextjs e2e-stability.md, then mocking.md if data | waitForTimeout, retries |
| "Add a server action to delete a list" | nextjs section 3 (validate + authorize) | trusting the UI to hide it |
