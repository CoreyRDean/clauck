```mermaid
flowchart LR
    accTitle: TODO
    accDescr: TODO
    A[Before] --> B[After]
```

## Why

<!--
Replace the sample flow with the actual change. You can use a screenshot, chart
or diagram instead. Give it specific alt text that explains what a reader should notice.
Use synthetic data. Remove private paths, identifiers, secrets and account details
from the visual, its metadata and this text. Preview it as a reviewer.
Keep Why directly below the visual. See docs/pr-examples/ for examples.
Check a draft with /usr/bin/python3 -B tools/check_pr.py path/to/pr.md
-->

<!-- Who has the problem, what happens today and why does it matter? -->

## What changed

<!-- Describe the observable difference. Link the issue or relevant INTENT.md decision if useful. -->

## Risk

- **Boundary** <!-- What can this change affect? What stays outside its scope? -->
- **Privacy** <!-- What data is read, stored or shared? -->
- **Compatibility** <!-- What happens to existing installations and saved work? -->
- **Rollback** <!-- How can someone undo the change safely? -->

## How to test

1. <!-- Give the setup and exact command or steps. Use synthetic data. -->

- **Expected** <!-- What should the reviewer observe? -->
- **Verified** <!-- What did you actually observe? Give evidence, or say what you could not run and why. -->
- **Limits** <!-- Which conditions or environments still need a check? -->

## Decision

<!-- What should the reviewer decide? Name any open question or blocker. -->
