# Routing cases (react pack)

| Request | Load | Must not load or do |
| --- | --- | --- |
| "This list loses focus when I filter it" | react (keys) | effects to restore focus |
| "Show a total that updates with the cart" | react (derive during render) | a synced state + effect |
| "Load the recipes when the page opens" | react (data layer), nextjs if Next | a bare fetch in useEffect |
| "Write tests for the Save button" | react (test ids, role assertions) | mocking the component |
