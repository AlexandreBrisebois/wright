# Routing cases (python pack)

| Request | Load | Must not load or do |
| --- | --- | --- |
| "Parse this webhook into our order model" | python (boundary parsing) | raw dicts passed inward |
| "This async endpoint is slow under load" | python (asyncio: blocking calls) | more workers as the fix |
| "Make the expiry check testable" | python (injected clock) | datetime.now() in the rule |
| "Add a migration for orders" | postgres | the python pack alone |
