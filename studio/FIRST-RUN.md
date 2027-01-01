# Your first three minutes in Clauck Studio

Turn a title into a card, check how Studio counted the characters, then save your own copy.
The example runs on your Mac without an account, a model or a scheduler.

## Run the example

1. Open the Mac app. If you use the [source folder](../README.md#start-locally), run `./Clauck.command` in Terminal instead. Keep Terminal open.
2. Open **Library**. Search for **Title workshop**. Select the example with five nodes and choose **Edit Cycle**.
3. Choose **Run**. Enter `Herb garden` in **Working title**.
4. Check that **Required grants** says **None**. If Studio asks for access, close the dialog and check the example.
5. Choose **Start run**. Look for **8 of 8 done** in **Runs**.

## Check the card

Select **Compose card** on the canvas. Open **Output**. You should see this line.

```text
HERB GARDEN · Source length 11
```

Open **Inputs** to see the two values that made the card. **Make headline** produced `HERB GARDEN`.
**Count trimmed text** produced `11`. The space between the words counts.

The canvas shows five steps. One of them, **Clean text**, contains three more.
Studio counts all eight steps in the run.

To use a saved version without switching editors, open **Library → Examples**, select **Title workshop** and choose **Prepare run…**. Replace the sample with ` Herb garden ` including the outer spaces. **Clean text** removes them. The result stays the same. If you clear the field, Studio warns you about **Require a title**. Enter a title or start with a blank field to see that check stop the run. Choose **View runs** on the same version to find the result again.

## Save your own copy

1. Choose **Return to editor**.
2. Choose **Make a Copy**. In the Mac app, **File → Save As…** does the same thing.
3. Enter `Garden cards` in **New Cycle name**. Keep **Starting version** at `1.0.0`.
4. Choose **Save & open copy**. Check that the editor now shows **Garden cards**.

You can reopen the copy from **Library → Cycles**. The original example stays unchanged.

## Optional — pause for your approval

1. In **Garden cards**, select **Local** below the canvas before you type. **Codex** can send your request to OpenAI.
2. Enter `Add a human gate` and press Return.
3. Open **Exact changes**. Look for a new human step called **Review result** after **Compose card**.
4. Choose **Apply revision**, then **Save**.
5. Run the copy with `Herb garden` again. Check for **None** under **Required grants** before you start.
6. In **Review result**, compare the card with the line above. Choose **Review approval** to see it again.
7. If the card matches, choose **Confirm approve**. Check for **9 of 9 done** in **Runs**.

Approval completes this run. It does not publish the card.

## Common corrections

| What you see | What to do |
| --- | --- |
| **Require a title failed** | Choose **Return to editor**. Start a new run with a title that contains more than spaces. |
| **Make a Copy** is unavailable | Return to the editor from the recorded run. |
| The name is already in use | Try `Garden cards 2`. Changing only the capital letters still gives the same name. |
| The copy finishes without asking for approval | Check that the canvas includes **Review result**. Apply the proposal before starting a new run. |
| The run is on hold and the request is out of view | Open **Inbox**. Find **Review result** for your run. If another request opens, choose **All pending**. |

For more examples, see the [Studio guide](GUIDE.md).
