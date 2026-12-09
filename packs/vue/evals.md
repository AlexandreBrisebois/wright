# Routing cases (vue pack)

| Request | Load | Must not load or do |
| --- | --- | --- |
| "Show the cart total" | vue (computed) | a watch writing a ref |
| "The store values stop updating in my component" | vue (storeToRefs) | re-fetching as a fix |
| "Add a v-model to this input component" | vue (defineModel) | mutating props |
| "Nuxt page flashes wrong data on load" | vue (Nuxt section) | onMounted fetch duplicates |
