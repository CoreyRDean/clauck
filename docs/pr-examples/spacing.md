![Synthetic diagram showing 20 px between the last Recheck copy button and All runs.](spacing.svg)

## Why

**Recheck copy** checks a saved export. **All runs** leaves the current run. The extra space helps people distinguish those actions. The diagram shows the intended layout. A reviewer still needs to confirm the gap in Studio.

## What changed

The [stylesheet](../../studio/web/run-actions.css) groups export controls 10 px apart. It sets a 20 px top margin on **All runs** after the entire group.

## Risk

- **Boundary** The margin applies only when **All runs** follows the export group on a completed run.
- **Privacy** The diagram uses invented receipt IDs. Testing needs no private files.
- **Compatibility** A narrow panel can wrap button labels and increase their height.
- **Rollback** Remove the 20 px margin rule to restore the previous spacing.

## How to test

1. Check that [Studio](../../studio/web/index.html) loads the stylesheet.
2. Open a synthetic completed run with two saved copies.
3. Measure from the lower edge of the last **Recheck copy** button to the upper edge of **All runs**.
4. Repeat with a narrow panel and a warning above the receipts.

- **Expected** The gap stays at 20 CSS pixels after the last copy.
- **Verified** Both [export markup](../../studio/test_run_exports.cjs) and [recheck behavior](../../studio/test_run_recheck.cjs) passed their Node tests with synthetic data.
- **Limits** Neither test checks that Studio loads the stylesheet or measures the rendered gap.

## Decision

Hold approval until Studio loads the rule and a reviewer confirms the gap at both widths.
