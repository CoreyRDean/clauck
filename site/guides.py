"""Reviewed text for the private guide editions. No runtime rendering service."""

GUIDES = {}


def page(slug, title, summary, tags, body):
    if slug in GUIDES:
        raise ValueError(slug)
    GUIDES[slug] = dict(title=title, summary=summary, tags=tags, body=body.strip())


page("guide", "What would you like to do?",
     "Start with a short title. Follow it through a Cycle on the canvas, in a terminal or in your own tools.",
     "docs documentation help getting started learning", """
<div class="actions">
<a class="btn primary" href="#examples">Try Title workshop</a>
<button class="btn secondary" data-action="search">Search the guides</button>
</div>
<p class="muted">Press / or use ⌘ K or Ctrl K. Use the arrow keys to choose a result and Enter to open it. Escape closes search.</p>
""")

page("how", "Make a headline from a title",
     "Type a title with a space at each end. One step removes the spaces. Two branches use that same text.",
     "example title workshop herb garden output uppercase blank trim count characters length how it works", """
<p><a class="btn primary" href="#examples">Open the working example</a></p>
<h2>Follow the words</h2>
<ol>
<li><strong>Working title</strong> accepts <code> Herb garden </code>. The spaces count here.</li>
<li><strong>Clean text</strong> runs a saved child Cycle. It trims both ends and stops at <strong>Require a title</strong> if the result is empty.</li>
<li><strong>Make headline</strong> produces <code>HERB GARDEN</code>.</li>
<li><strong>Count trimmed text</strong> counts the 11 characters in <code>Herb garden</code>, including the space between the words.</li>
<li><strong>Compose card</strong> combines the branches. The result is <code>HERB GARDEN · Source length 11</code>.</li>
</ol>
<p>Try <code>Straße</code>. The result contains <code>STRASSE</code> and a length of 6. The count uses the original trimmed Unicode code points. Uppercase can change the number of letters.</p>
<h2>What ran here?</h2>
<p>This page calculates the result locally with a fixed example. The Studio runtime and its tools stay off. The same fixture ran separately with the CLI and runner in each tested edition. The tools and the browser can use different Unicode versions.</p>
<p><a href="title.json" download="title.json">Save Title workshop 1.0.1</a> with Clean text 1.0.0 included. The file is plain JSON. You can also save the <a href="inputs.json" download="inputs.json">matching input</a>.</p>
<p>Next, <a href="#fix">repair an empty title</a> or <a href="#studio">add a human decision</a>.</p>
""")

page("fix", "Require a title failed",
     "Clean text found only spaces. It stopped before either branch produced a result. Your Cycle can stay as it is.",
     "help errors troubleshooting blank title empty input clean/valid runner exit 3 missing output no card", """
<ol>
<li>Open <a href="#examples">Title workshop</a> and select <strong>Try a blank title</strong>. Check that neither branch has a result.</li>
<li>Type <code>Herb garden</code> into <strong>Working title</strong>. A change clears the old result.</li>
<li>Press Enter or select <strong>Run example</strong>. Check for <code>HERB GARDEN · Source length 11</code>.</li>
</ol>
<h2>If you used the terminal</h2>
<p>With <a href="empty.json" download="empty.json">the spaces-only input</a> the offline runner exits with code 3. Its issues name <code>clean/valid</code>. The output object is empty. Use <a href="inputs.json" download="inputs.json">inputs.json</a> and repeat the <a href="#cli">offline command</a>.</p>
<p>If a different step failed, read its issue first. A missing permission or a pending human decision needs a different response. <a href="#trouble">Find the next step</a>.</p>
""")

page("install", "Start with Studio on a Mac",
     "This is a private preview. Use a reviewed Studio source bundle you already have, or open the installed preview on your Mac.",
     "macos requirements launcher install removal uninstall update version open local tools", """
<p>These steps match Studio <strong data-edition></strong>. The public <a href="https://github.com/CoreyRDean/clauck" rel="noreferrer" target="_blank">Clauck repository</a> may have different files. This page offers the <a href="#examples">browser lesson</a> to anyone without a matching preview. There is no app download here.</p>
<h2>Open the app</h2>
<p>If Studio is installed, open it and check the version in the top bar. Use the preview selector above to match the guide. Open <strong>Graphs</strong> and choose the five-step <strong>Title workshop</strong> example.</p>
<h2>Start from a reviewed bundle</h2>
<ol>
<li>Check for Apple’s Command Line Tools and <code>/usr/bin/python3</code> version 3.9 or newer. Check the bundle’s origin and version.</li>
<li>In Terminal, open the folder that contains <code>Clauck.command</code>. Run the command below. Keep Terminal open.</li>
</ol>
<pre><code>./Clauck.command</code></pre>
<p>If the browser stays closed, use the full local address shown in Terminal. Keep it private. To keep a separate workspace, start the launcher with <code>--home</code> and an absolute path to an owner-only folder.</p>
<p><a class="btn primary" href="#studio">Add a human decision</a></p>
<h2>Stop or remove the preview</h2>
<p>Finish or pause active work. Quit the app or stop the launcher in Terminal. Back up the entire workspace while Studio is stopped, including its lock files. The default Mac folder is <code>~/Library/Application Support/Clauck Studio/</code>. It contains private, unencrypted records.</p>
<p>Move only the app or extracted tools you intend to remove to the Trash. Keep the workspace and backup until you verify recovery. Remove any corresponding MCP client entry or PATH change you made. A separate scheduler has its own installation.</p>
""")

page("studio", "Pause for a person in Studio",
     "Add one decision after Compose card. The original example has no human approval. The revised Cycle waits for your choice.",
     "mac review human gate inbox builder approval confirm local save working title", """
<p>Use <a href="#install">Studio <span data-edition></span></a> and the five-step <strong>Title workshop</strong>. If you have edited your copy, start with a separate copy of the original. No provider or model credit is needed.</p>
<ol>
<li>Choose <strong>Local</strong> below the canvas. Enter <code>Add a human gate</code> and press Return.</li>
<li>Open <strong>Exact changes</strong>. Look for a new human step named <strong>Review result</strong>. Choose <strong>Apply revision</strong>, then <strong>Save</strong>.</li>
<li>Choose <strong>Run</strong>. Enter <code>Herb garden</code> in <strong>Working title</strong>. Check that <strong>Required grants</strong> says <strong>None</strong>. Choose <strong>Start run</strong>.</li>
<li>Open <strong>Review result</strong> from the run or <strong>Inbox</strong>. Compare the text with <code>HERB GARDEN · Source length 11</code>.</li>
<li>If it matches and you want to approve this example, choose <strong>Review approval</strong>. Inspect the exact text again. Choose <strong>Confirm approve</strong>. Look in <strong>Runs</strong> for <strong>9 of 9 done</strong> and <strong>Finished</strong>.</li>
</ol>
<p>The count includes steps inside Clean text. The decision covers this draft only. A changed draft needs a new decision. You can inspect past work in <strong>Runs</strong> and return to <strong>Graphs</strong> to edit.</p>
<p>Compare the <a href="#cli">offline check</a> or <a href="#how">see how the card was made</a>.</p>
""")

page("cli", "Check a title in Terminal",
     "Use the offline runner to check the same five-step Cycle. It needs no account and saves no run history.",
     "terminal command line python clauck-run.pyz runner validate run cli grants install prerequisites", """
<p>Use Python 3.9 or later with zlib. Get <code>clauck-run.pyz</code> from a trusted Studio <span data-edition></span> tool bundle. If you have its reviewed source with <code>tools/package_cli.py</code>, build the tools in a new folder from that source root.</p>
<pre><code>python3 -ISB tools/package_cli.py dist-headless</code></pre>
<p>Put the runner, <a href="title.json" download="title.json">title.json</a> and <a href="inputs.json" download="inputs.json">inputs.json</a> together in a clean directory. Open Terminal there. Review the runner’s origin and confirm its SHA-256 digest with the trusted build record before running it.</p>
<details><summary>Matching runner digest</summary><p><code data-hash="runner"></code></p><p>A matching digest identifies bytes. Establish the source of the build separately.</p></details>
<h2>Validate first</h2>
<pre><code>python3 -ISB clauck-run.pyz validate --graph title.json --summary</code></pre>
<p>Validation inspects the graph without running it. Check that it has no effects. It has eight steps when you include Clean text. A message about older input names is expected for this example. Keep <code>title</code> as the input key.</p>
<h2>Run once</h2>
<pre><code>python3 -ISB clauck-run.pyz run --graph title.json --input inputs.json --stable --json</code></pre>
<p>Expect exit code 0 and <code>completed</code>. In <code>outputs.card</code>, look for <code>HERB GARDEN · Source length 11</code>. The model call limit is zero.</p>
<p>Try the <a href="#fix">blank-title check</a> next. For an approval, open <a href="#studio">Studio</a>. A waiting offline run exits with 2. It has no saved decision to resume.</p>
<p>See <a href="#commands">all commands</a> or <a href="#ci">use both checks in CI</a>.</p>
""")

page("mcp", "Connect an MCP client",
     "Have your client ask a local Studio server to validate the title, start one saved occurrence and read its card.",
     "model context protocol server tools/list initialize stdio permissions scope client occurrence home MCP studio_start", """
<p>The Model Context Protocol (MCP) client sends requests. The full CLI provides the server over standard input and output. Your client may have separate provider costs and data policies. Use the synthetic title only.</p>
<h2>Connect privately</h2>
<ol>
<li>Obtain <code>clauck-cli.zip</code> from the reviewed Studio <span data-edition></span> bundle. Check its origin and digest. Extract the entire folder into an empty private directory.</li>
<li>Prepare a separate local folder you own with mode <code>0700</code> on a POSIX filesystem with file locks. Its journal contains plaintext. Use a disposable workspace for this exercise.</li>
<li>Set the client’s server command to the absolute path of your Python 3 executable. Set its argument list as below. Replace both sample paths. Use the same workspace on each reconnect.</li>
</ol>
<pre><code>["-ISB", "/absolute/path/clauck-cli/clauck", "mcp", "--home", "/absolute/private/workspace"]</code></pre>
<details><summary>Matching CLI archive digest</summary><p><code data-hash="cli"></code></p></details>
<h2>Ask for one run</h2>
<ol>
<li>After initialization, inspect <code>tools/list</code>. For this example permit only <code>studio_validate</code>, <code>studio_start</code> and <code>studio_read</code> in your client. Check who can see the result.</li>
<li>Pass the complete object from <a href="title.json" download="title.json">title.json</a> as <code>graph</code> to <code>studio_validate</code>. Stop if the effects list has entries.</li>
<li>Use <code>studio_start</code> once with that same graph, <code>inputs</code> set to <code>{"title":" Herb garden "}</code>, a fresh 32-character lowercase hex <code>occurrence</code> value, and <code>grants</code> set to <code>[]</code>. Keep the returned run ID.</li>
<li>Call <code>studio_read</code> with that <code>id</code>. If it is running, read the same ID again. When complete, <code>states.card.output</code> should contain <code>HERB GARDEN · Source length 11</code>.</li>
</ol>
<p>If the connection drops, check the same occurrence in the same workspace before starting anything else. A client connection alone confers no human approval. Keep account setup and access decisions with the owner.</p>
<p><a href="#commands">Review the exposed tools</a> or <a href="#privacy">check what stays local</a>.</p>
""")

page("ci", "Check the example in GitHub Actions",
     "Test one good input and one blank title. Keep a failed check visible without printing private data.",
     "automation continuous integration CI runner job actions GitHub exit code script tests", """
<p>First run the <a href="#cli">offline example</a> on a Mac. Put its trusted <code>clauck-run.pyz</code> beside <a href="title.json" download="title.json">title.json</a>, <a href="inputs.json" download="inputs.json">inputs.json</a>, <a href="empty.json" download="empty.json">empty.json</a> and the <a href="check_title.py" download="check_title.py">test script</a>. Use a clean directory named <code>lesson</code>. From its parent run this check for the selected preview.</p>
<pre><code>python3 -ISB lesson/check_title.py <span data-version></span></code></pre>
<p>Expect <code>Title workshop passed both checks.</code> A missing file, a changed digest, an incorrect result or an unexpected exit code fails the check.</p>
<h2>Use a reviewed job</h2>
<p>This is a sample step for an existing trusted GitHub Actions job. The job must already have Python and the reviewed <code>lesson</code> directory. Use a read-only checkout, no deployment keys and a runner you trust. Keep the test and its pins outside untrusted changes. Check the runner cost before enabling a workflow.</p>
<pre><code>- name: Check the title and its failure case
  run: python3 -ISB lesson/check_title.py <span data-version></span></code></pre>
<p>This preview tests the script locally. A hosted job has not run. For a waiting or held step, let a person review the saved Cycle in Studio. Never convert an unfinished result into a passing check.</p>
""")

page("commands", "Command reference",
     "Find a command in the selected preview. Each link opens that entry for the same version.",
     "cli flags schemas mcp server runner reference commands help list describe options tool names", """
<p>This reference comes from the packaged runners, CLI command schemas and MCP tool lists. The listed versions share the names and required fields shown here. A listed command can still need authorization. Review its full schema before using it.</p>
<pre><code>python3 -ISB clauck-cli/clauck commands --json
python3 -ISB clauck-cli/clauck describe validate</code></pre>
<p><button class="btn secondary" data-action="search">Find a command</button></p>
""")


page("concepts", "Read a Cycle",
     "An Input supplies a value. A wire takes it to a step. A step produces a result or tells you what it still needs.",
     "concept map nodes inputs wires outputs secret cog skill cycles dynamic cycles loop review approval folder", """
<h2>Start with the title</h2>
<p><strong>Working title → Clean text → two branches → Compose card.</strong> The words start as one Input. A wire carries the trimmed title to each branch. One branch changes its case. The other counts characters. The last step combines their outputs.</p>
<h2>Choose the right unit</h2>
<ul>
<li>A <strong>Cycle</strong> is the saved workflow. A Cycle can call another Cycle. Title workshop pins a particular version of Clean text.</li>
<li>A <strong>Dynamic Cycle</strong> creates a plan for the input that arrives. Inspect the proposed steps and their effects. An approval for a previous plan does not approve this one.</li>
<li>A <strong>Loop</strong> feeds a result into the next pass. Review its stop rule and what will happen on a failed check.</li>
<li>A <strong>Cog</strong> is the proposed reusable setup for an individual step. It can describe required inputs or tools. This collection has no installable Cog yet.</li>
</ul>
<h2>Decide what may continue</h2>
<p>A Check tests a condition. A Review records findings. A person makes an explicit decision. If one path allows a draft to continue with failed findings, those failures remain part of its history. Approval of a draft cannot confirm a later delivery.</p>
<p>Try <a href="#studio">a real approval on a Mac</a>. For agents, <a href="#tools">review the required tools</a> before starting a run.</p>
""")

page("tools", "Set up an agent before a run",
     "Check what the agent needs to read, which tools it can use and what could leave your Mac. A skill gives instructions. Access needs its own review.",
     "Check saved version missing save response Finish save compare again reader recovery provider setup codex agent tools builder skills saved tool sets file reader read originals names only reader fix registration allowlist MCP client public web search Exa files grants secrets credits permissions", """
<h2>Start with Builder</h2>
<p>Use <strong>Local</strong> to add the example’s decision offline. For a model-assisted revision, check the selected provider, request and included workflow data first. A model call can use your allowance. Review the proposed graph and any unresolved requirements before applying changes.</p>
<p>In Builder, choose <strong>Review resources</strong>. Select an Agent and open <strong>Choose skills &amp; tools…</strong> to inspect its guidance and connected tools. Confirm the exact server and tool names in any MCP client connection. Leave unfamiliar tools off.</p>
<div data-since="63">
<h2>Fix a reader before a run</h2>
<p>The researcher needs a passage but can only list names. Check who can read, compare a fix, then undo it. This exercise stops before a run starts.</p>
<!-- reader-recording -->
<p><a class="btn primary" href="reader-exercise.zip" download="reader-exercise.zip">Download the reader exercise</a></p>
<p>Unzip the example. It contains one graph and twelve short text files in six folders. Use a clean editor in the Mac preview. Save any work you have open first.</p>
<details class="readerTranscript"><summary>Follow along with the sample files</summary>
<ol>
<li><strong>0:00 · Find the missing reader.</strong> Open <strong>JSON → Import file</strong>, choose <code>reader-example.json</code>, then select <strong>Apply JSON</strong> and <strong>Save</strong>. Open <strong>Run → Tools by role → Academic researcher</strong>. Choose <strong>Review originals</strong> and use <strong>Local references</strong>. Set the attempt limit to 27 for this example.</li>
<li><strong>0:15 · Select the sample files.</strong> Choose the six Plot folders. Select all twelve files, then clear <code>Growth.md</code> in Plot 1. The folder list counts files that Studio can offer. Check the selection count below it for the eleven you kept. Allow access to those sample files. Leave model permission off.</li>
<li><strong>0:28 · Check what the Agent can do.</strong> Choose <strong>Back to role</strong>. The researcher shows <strong>Names only</strong>. Select <strong>Review reader → Review reader fix</strong> and inspect List files, Search text and Read files.</li>
<li><strong>0:38 · Try Cancel.</strong> Applying the change to this run would keep the saved graph unchanged. Select <strong>Cancel</strong> instead. The eleven files stay selected.</li>
<li><strong>0:45 · Save a new version.</strong> Reopen the reader fix. Choose <strong>Save a new workflow version → Save version &amp; use here</strong>. Check that version 1.0.1 shows <strong>Read files · 11 files</strong> on the researcher. This is the planned access. Saving does not approve a model call.</li>
<li><strong>1:00 · Undo.</strong> Choose <strong>Undo last change</strong>. The researcher returns to <strong>Names only</strong>. Check that the selection and attempt limit are intact. Close Run without starting. In <strong>Graphs</strong>, find <strong>What can each step use?</strong> and compare the two saved versions.</li>
</ol>
</details>
<p data-before="65">If the save response is missing, check both versions in Graphs before trying again. A saved graph by itself cannot confirm that Studio linked the versions.</p>
<section data-since="65">
<h2>Check a reader save after an interruption</h2>
<p><strong>Build 65 and later.</strong> The recording above shows the normal path in build 63. Use these steps if Studio loses the reply after <strong>Save version &amp; use here</strong>. You can follow along without interrupting a real save.</p>
<p>Choose <strong>Check saved version</strong>. Studio reads the old and new copies, the link between them and the selected originals. The check writes nothing. Find the button that appears after the check.</p>
<details><summary>Use saved version here</summary><p>The two copies and their link match. Use the saved version to return to setup. Studio checks the match again before switching versions.</p></details>
<details><summary>Finish save &amp; use here</summary><p>The copies match but the link is missing. This action completes that link.</p></details>
<details><summary>Save again &amp; use here</summary><p>Studio found neither the new copy nor its link. Review the selection before you save.</p></details>
<details><summary>Compare again or cancel</summary><p>If a file or version changed, review the new comparison before you save. Cancel if it no longer matches the change you wanted.</p></details>
<p>Check the selected originals and the attempt limit before you confirm access for the new version. No action here starts a run.</p>
</section>
</div>
<h2>Give two Agents the same MCP tools</h2>
<p>Choose an Agent, then <strong>Choose skills &amp; tools… → MCP servers</strong>. The server list comes from local registrations. The Studio MCP server that a client connects to is a separate service.</p>
<div data-before="62"><p>In this preview, select tools separately on each Agent. The <strong>Saved tool sets</strong> list first appears in <a data-fixed href="#tools/0.1.61">build 62</a>.</p></div>
<div data-since="62">
<ol>
<li>Review a registration you trust. Connecting can start a command on your Mac or contact a server. Cancel before connecting if the command, arguments or host differ from what you expect.</li>
<li>Select the tools you need. Choose <strong>Use selected tools → Keep setup…</strong>. Name the set after its purpose. Leave account details out.</li>
<li>Choose <strong>Save tool set</strong> to keep the list on this Mac. Choose <strong>Apply to Agent</strong> to change this step. Canceling the graph edit leaves the saved list in place.</li>
<li>On the second Agent, expand <strong>Saved tool sets on this Mac</strong>. Choose <strong>Review setup</strong> and compare the registration. If it matches, connect and check that the list includes only the tools you selected. Choose <strong>Connect saved tools</strong> and apply the choice.</li>
</ol>
<p>If a tool or registration changed, review a new selection. <strong>Forget…</strong> removes a shortcut. Existing Agents keep their saved choices. To change an Agent, use <strong>Remove</strong> and apply the change.</p>
</div>
<p>A name cannot verify an account. Each run has its own access review. A saved selection does not sign you in, grant access or approve a call.</p>
<h2>Distinguish originals from working files</h2>
<p>Choose the originals for a read-only document input. The private working folder for a run can be empty even when the agent has working-file access. Confirm which agents can see the originals. In <strong>Runs</strong>, inspect actual tool requests and results for that step.</p>
<h2>Follow public leads</h2>
<p>For a public task, review <strong>Agent tools</strong> and <strong>Who gets run tools</strong>. Select <strong>Let Agents choose searches</strong>, review the public topic and select the agents. They can choose follow-up searches within that scope. Exact searches are another option. Keep private terms out of both. Search excerpts alone do not verify the original pages.</p>
<h2>Providers and Secrets</h2>
<p>Review the configured provider, eligibility, selected account, credit choice and any holds in Studio. Do not paste account secrets into a prompt, skill, graph, example input or saved output. A Secret is a sensitive value such as an API key. If a required credential has no supported local binding, keep that step stopped. This lesson includes no credentials or secret manager.</p>
<p><a href="#privacy">See where data goes</a> or <a href="#trouble">check a blocked run</a>.</p>
""")

page("catalog", "Browse the sample collection",
     "One local Cycle contains another. You can inspect both before you download the example. This collection works without a registry.",
     "examples cogs cycles packages library marketplace catalog install download version pins source license try safely patch mismatch file changed garden labels rehearsal video", """
<h2>Title workshop · Cycle 1.0.1</h2>
<p>Supply a text title and get a card. The example declares no external effects. Its source is the portable Studio example. Review the <a href="LICENSE.txt">MIT license</a> and <a href="title.json">complete JSON</a>.</p>
<div class="actions"><a class="btn primary" href="#examples">Try Title workshop</a><a class="btn secondary" download="title.json" href="title.json">Save the Cycle</a></div>
<h2>Clean text · Included Cycle 1.0.0</h2>
<p>Find the pinned child inside the same file. It trims text and requires a nonempty title. Keep it with its parent for this lesson. No second download or network lookup is needed.</p>
<h2>Cogs</h2>
<p>A Cog packages one reusable step. In the <a href="@@STORE@@">offline store preview</a>, choose <strong>Two garden labels</strong> and inspect <strong>Clean a label</strong>. Both input paths use the same Cog. Compare the two versions of <strong>Garden heading</strong> to see how a writing skill changes. These examples are separate from Title workshop.</p>
<p>Store downloads use an experimental package format. You can open the Title workshop file above in each listed preview.</p>
<p data-before="61">This build cannot match a Store download. Use the browser to inspect the sample, or see the <a data-fixed href="#catalog/0.1.60">build 61 instructions</a>.</p>
<div data-since="61">
<h2>Try Two garden labels in Studio</h2>
<p>Use the Mac preview from build 61 or later. The example needs no account, model or network connection. Keep the original JSON file. If you have an unsaved draft, save it before switching graphs.</p>
<!-- label-recording -->
<p>Start with <strong>Two garden labels</strong> in the samples. After you download it, open <strong>Graphs → Cycle Library → Store preview → Match a download…</strong> in Studio.</p>
<p><a class="btn primary" href="@@STORE@@">Open the sample collection</a></p>
<details class="labelTranscript"><summary>Step-by-step transcript and expected result</summary>
<ol>
<li><strong>0:00 · Check the Cog.</strong> Choose <strong>Two garden labels</strong> 1.0.0. Open <strong>Clean a label</strong>. Both paths use version 1.0.0 of this step to trim spaces. Go back, choose <strong>Review download</strong>, then <strong>Download package</strong>.</li>
<li><strong>0:16 · Find the file check.</strong> Open <strong>Graphs → Cycle Library → Store preview</strong>. Choose <strong>Match a download…</strong> and select your file. Studio checks the entire file against the samples bundled with this build.</li>
<li><strong>0:25 · Recover from a mismatch.</strong> The demonstration changes one byte in a copy. Studio refuses it even though the name and size match. Choose the unchanged download. If that fails, check the source and version. Leave the file outside the library until they match.</li>
<li><strong>0:33 · Review the copy.</strong> Check the name, version, both uses of the Cog, access needs and license. Choose <strong>Review and save</strong>. If you agree to the license, accept it and choose <strong>Save to Graphs</strong>. This keeps a local copy and leaves your current graph in place.</li>
<li><strong>0:46 · Try both paths.</strong> Choose <strong>Open graph → Try safely</strong>. Type <code>Sage</code> in Seed note and <code>Basil</code> in Harvest note. Add two spaces on both sides of each name and choose <strong>Rehearse</strong>.</li>
<li><strong>0:56 · Check Both results.</strong> The five steps finish. The seed value is <code>Sage</code> and the harvest value is <code>Basil</code>, each without extra spaces. Press Escape to return to the graph. This local rehearsal leaves no saved run.</li>
</ol>
</details>
<p>The optional writing example uses a skill. Check its wording before keeping that exact version. You can keep earlier versions for other workflows. Saving a package or skill starts no run and grants no access.</p>
</div>
<h2 data-since="64">A file from another source</h2>
<p data-since="64"><a href="#compare">Check a private package</a>. Compare two versions of a plant label Cog and keep the first copy.</p>
<h2>Before reusing a package</h2>
<p>Verify the publisher independently. Check the version, exact files, dependency pins, license and required access. Keep an existing local copy intact until you have inspected a change. A matching name or digest alone cannot identify an authorized publisher.</p>
""")

page("compare", "Check a private package",
     "Try two versions of one Cycle on your Mac. See how a change to one Cog affects both paths, then keep the first version.",
     "private files two plant labels compare draft cog pin graph dependency license source publisher save copy unconfirmed inspect Graphs transfer reply", """
<p data-before="64">This preview does not support this private package check. Use <a data-fixed href="#compare/0.1.63">Studio 0.1.63 · build 64</a> for this exercise. You can still inspect <a href="#catalog">the samples</a> here.</p>
<div data-since="64">
<p><strong>Studio <span data-edition></span> · local exercise.</strong> These examples use text only. They need no connection, account, model or paid calls. The browser does not read your files. You select a download in Studio.</p>
<h2>What changes</h2>
<p>Both versions use one Cog twice. Version 1 trims spaces from both plant labels. Version 2 converts both labels to uppercase. With <code>Sage</code> as the input, version 1 returns <code>Sage</code> and version 2 returns <code>SAGE</code>.</p>
<div class="actions"><a class="btn primary" href="plant-labels-1.0.0.json" download="plant-labels-1.0.0.json">Save version 1.0.0</a><a class="btn secondary" href="plant-labels-2.0.0.json" download="plant-labels-2.0.0.json">Save version 2.0.0</a></div>
<p><strong>Check the source.</strong> This lesson uses the fictional publisher address <code>workshop.example.invalid</code>. A matching file can still come from an unknown sender. Check each release, its dependencies and its license before you trust it.</p>
<details><summary>File checksums · SHA-256</summary>
<p>Compare the value in <strong>File and graph details</strong> with the corresponding file below. A graph pin identifies a different object.</p>
<p>Version 1.0.0</p><pre><code>1d49cbc05332aebf9664810b3656b7b585889ab2c0c3106eea29e96d8a6a4415</code></pre>
<p>Version 2.0.0</p><pre><code>e1bfc228ee780219719a79a53fe3b60bb12eca1d315161d631cc06a890c766b0</code></pre>
</details>
<h2>Keep a known copy</h2>
<!-- plant-recording -->
<div class="plantTranscript">
<ol>
<li><strong>0:00 · Open the library.</strong> In Studio, choose <strong>Graphs → Cycle Library → Store preview → Inspect a private file</strong>.</li>
<li><strong>0:14 · Inspect version 1.</strong> Choose <code>plant-labels-1.0.0.json</code>. Check the source, the two uses of the Cog and the <strong>Local transforms only</strong> description.</li>
<li><strong>0:30 · Read both licenses.</strong> Expand <strong>Licenses and release pins</strong>. Check the Cycle and its Cog. If you trust the file and accept both licenses, select the checkbox and choose <strong>Save to Graphs</strong>. If this exact version is already saved, continue to the comparison.</li>
<li><strong>0:45 · Recover a missing reply.</strong> The video simulates a lost reply after a successful local save. You normally skip this step. If Studio cannot confirm your save, choose <strong>Check saved copy</strong>. Look for <strong>This exact package is already in Graphs</strong> before you continue.</li>
<li><strong>0:53 · Compare version 2.</strong> Choose <strong>Choose another file</strong> or open <strong>Inspect a private file</strong> again. Select <code>plant-labels-2.0.0.json</code>. Under <strong>Other versions on this Mac</strong>, find version 1. The dependency pins and graph steps changed.</li>
<li><strong>1:05 · Keep the first copy.</strong> Choose <strong>Cancel</strong> to leave version 2 unsaved. Version 1 stays in Graphs. Saving and comparing packages do not start a run or grant access.</li>
</ol>
</div>
<p>In a package that requires model or tool setup, Studio can show <strong>Review only</strong>. Inspect the requirements before you choose another path.</p>
<p><a href="#catalog">Try a sample in Studio</a> · <a href="#commands">Check the command reference</a> · <a href="#updates">Preview changes</a></p>
</div>
""")

page("trouble", "Find why a run stopped",
     "Read the first step that needs attention. A missing value, a permission decision and an uncertain result each call for a different action.",
     "troubleshooting failure long running timeout pause waiting grant expired missing secret delivery budget stuck repair retry denied", """
<h2>A check failed</h2>
<p>For <a href="#fix">Require a title failed</a>, correct the input. For a review, inspect the failed findings and the exact draft. A new revision can use more attempts. If a retry would repeat the same request with no new information, inspect the available evidence first.</p>
<h2>A file, connection or credential is missing</h2>
<p>Open the run setup and check the actual step, scope and identity. If access expired, review the request again. If the client cannot reach its local service, check its command and workspace. Keep a missing Secret private. <a href="#tools">Review agent access</a>.</p>
<h2>The call has taken a long time</h2>
<p>Use the running call’s controls to keep waiting or request a stop. Before repeating an interrupted call, check its status, account use and any saved effects. Leave an uncertain charge or write on hold until you can reconcile it.</p>
<h2>The offline runner returned a code</h2>
<p>0 means the run completed. 1 indicates a rejected request or a local error. 2 means a wait or hold. 3 means failure or a stop. Use output only from a completed run. For an interrupted script, inspect its effects before retrying.</p>
<h2>A result is missing</h2>
<p>Open the matching run and version. Look for the producing step’s output, its approval and any separate delivery record. A finished label alone cannot verify a file at the destination.</p>
""")

page("privacy", "Know what stays local",
     "The title lesson runs in memory. It accepts text only. This page has no upload, analytics, provider connection or account.",
     "privacy data retention access private storage account local workspace telemetry permissions", """
<p>Use fictional examples. The lesson reads no local documents, opens no network connection for your input and runs no downloaded package code. It keeps the example while you switch guides in this tab. Use <strong>Restore example</strong> to replace the title.</p>
<p>Guide links contain the preview version and topic. Following the GitHub link opens an external site. Saving a file writes a copy through your browser. Your browser or device may keep history or restore tabs.</p>
<p>Studio and the full CLI can keep private plaintext journals. A live provider can receive the input you authorize. A search can send terms to the search service. Read the scope and review costs before enabling either. See <a href="#tools">agent setup</a>.</p>
""")

page("support", "Choose where to run",
     "Start in the browser with a teaching example or use the reviewed Mac preview. No hosted execution service is required.",
     "platform support macOS desktop Mac Windows Linux browsers Safari Edge Chromium compatibility capabilities permissions paths", """
<div class="table" tabindex="0" role="region" aria-label="Platform comparison">
<table>
<caption>Private preview <span data-edition></span></caption>
<thead><tr><th scope="col">Surface</th><th scope="col">Browse and learn</th><th scope="col">Author and run</th></tr></thead>
<tbody>
<tr><th scope="row">Browser</th><td>Read the guides, try the fixed example and save its files.</td><td>No graph editor or general runtime on this page.</td></tr>
<tr><th scope="row">macOS</th><td>Use the page or the Studio example.</td><td>Studio editing, local execution, the offline runner and the CLI with MCP. Live tools need setup.</td></tr>
<tr><th scope="row">Windows</th><td>Use a compatible browser. Native checks are pending.</td><td>No verified desktop build or native CLI support in this preview.</td></tr>
<tr><th scope="row">Linux</th><td>Use a compatible browser. Native checks are pending.</td><td>The runner and POSIX CLI need host tests. No Studio desktop build is offered here.</td></tr>
</tbody></table>
</div>
<h2>What travels with the file?</h2>
<p>The text example uses no shell, file picker, local paths, provider, credential or network service. The file carries its child Cycle. Actual access decisions, local tools and account state stay with the host.</p>
<p>Before moving other work, check path separators and filename case, file locks, local storage, subprocess support, delivery destinations and the availability of each tool. Stop on an unavailable dependency or an expired permission. No browser upload or remote run is implied.</p>
<p><a href="#examples">Try the example</a> or <a href="#catalog">inspect the included files</a>.</p>
""")

page("updates", "Preview changes",
     "These are private Mac preview notes. Choose a build to open its example and matching command reference.",
     "release notes changelog migration updates older preview archive versions 0.1.58 0.1.59 0.1.60 0.1.61 0.1.62 0.1.63 0.1.64 build 59 60 61 62 63 64 65", """
<p>Selected preview <strong data-edition></strong>. These notes describe local candidates. They make no public release or download announcement.</p>
<h2>0.1.64 · build 65</h2>
<p>If a reader save loses its reply, check the saved copies and their link from setup. Resume a matching save, complete a missing link or compare again. Confirm access separately.</p>
<p><a data-fixed href="#tools/0.1.64">Check a reader save</a> · <a data-fixed href="#commands/0.1.64">Build 65 reference</a></p>
<h2>0.1.63 · build 64</h2>
<p>Inspect a private Cog or Cycle on your Mac. Check every license and compare versions before saving. Earlier copies and pins stay in place. Studio can check a save if the reply gets lost.</p>
<p><a data-fixed href="#compare/0.1.63">Compare two plant labels</a> · <a data-fixed href="#commands/0.1.63">Build 64 reference</a></p>
<h2>0.1.62 · build 63</h2>
<p>In Run, Tools by role follows your current choices. Jump to the file input, review a missing reader or check the public search scope. Use Back to role to return. The editor also loads fewer files at startup. Studio checks for a helper that already exited during MCP shutdown.</p>
<p>Existing runs keep their versions. No migration is needed. Check access again after changing a workflow. The preview shows the proposed setup. Only a run can tell you which tools an Agent used.</p>
<p><a data-fixed href="#tools/0.1.62">Try the reader exercise</a> · <a data-fixed href="#commands/0.1.62">Build 63 reference</a></p>
<h2>0.1.61 · build 62</h2>
<p>Save a selection of MCP tools on this Mac and review it on another Agent. No sign-in or permission travels with the set. Existing workflows keep their selections.</p>
<p><a data-fixed href="#tools/0.1.61">Reuse a tool set</a> · <a data-fixed href="#commands/0.1.61">Build 62 reference</a></p>
<h2>31 December 2026 · 0.1.60 · build 61</h2>
<p>Inspect sample Cogs and Cycles offline, match a download and keep a copy. A writing Cog can keep using the exact version of the skill you reviewed. The Store preview recognizes six bundled files.</p>
<p><a data-fixed href="#catalog/0.1.60">Rehearse Two garden labels</a> · <a data-fixed href="#commands/0.1.60">Build 61 reference</a></p>
<h2>31 December 2026 · 0.1.59 · build 60</h2>
<p>Look for separate counts for items to review and finished results in Inbox. Open a finished result, compare the producing step and approval, then return to the draft. Delivery still needs its own evidence.</p>
<p><a data-fixed href="#tour/0.1.59">Watch the shared example</a> · <a data-fixed href="#commands/0.1.59">Build 60 reference</a></p>
<h2>31 December 2026 · 0.1.58 · build 59</h2>
<p>When a reader needs an original document, preview the file input from Run. Check the recipients. Going back keeps the starting question and attempt limit. Applying a change requires a fresh access review.</p>
<p><a data-fixed href="#tour/0.1.58">Watch the shared example</a> · <a data-fixed href="#commands/0.1.58">Build 59 reference</a></p>
<h2>Moving between previews</h2>
<p>The same Title workshop file and inputs work in each listed preview. No conversion is needed for this example. Use the matching CLI and runner for each version. Save any draft and back up your stopped workspace before changing apps. Other saved work may have different requirements.</p>
""")

page("tour", "Watch a failed title get fixed",
     "See a blank input stop the example. Then correct the title and read both branches of the result.",
     "walkthrough video captions transcript demonstration first steps example lesson", """
<p>For preview <strong data-edition></strong>. The recording shows the shared browser lesson, recorded with the build 60 reference. It does not show the Mac app or its new tools. You need a compatible browser and no account. Use the player to pause, seek or replay. The on-screen captions include every instruction. The video is silent.</p>
<figure>
<video controls playsinline preload="metadata" poster="tour-poster.png" aria-label="Title workshop demonstration" aria-describedby="transcript">
<source src="title-tour.mp4" type="video/mp4">
</video>
<figcaption>Fixed browser example · Title workshop 1.0.1 · Clean text 1.0.0</figcaption>
</figure>
<div class="actions">
<a class="btn primary" href="#examples">Try the example</a>
<a class="btn secondary" href="#commands">Open the matching reference</a>
</div>
<h2 id="transcript">Walkthrough transcript</h2>
<ol>
<li>Start with Title workshop. The example shows <code>HERB GARDEN</code> and a source length of 11.</li>
<li>Select <strong>Try a blank title</strong>. The Require a title check fails. Both branches stop. There is no card to use.</li>
<li>Type <code>Herb garden</code>. The input has changed. Select <strong>Run example</strong>.</li>
<li>Read the headline and the source length. The card combines both values.</li>
<li>Open <strong>How it works</strong>. Use <strong>Open the working example</strong> to return to your result.</li>
</ol>
<p>Next, <a href="#studio">add an approval</a> or <a href="#cli">repeat the example in Terminal</a>.</p>
""")
