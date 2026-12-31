// A hosted preview has a protected index. Files, local servers and production keep their offline footer.
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {runInNewContext} from "node:vm";
import {join} from "node:path";

for (const dir of ["", "docs", "store"]) {
  const folder = join(process.argv[2], dir);
  const code = await readFile(join(folder, "review-link.js"), "utf8");
  const page = await readFile(join(folder, "index.html"), "utf8");
  assert.match(page, /<script defer src="review-link\.js"><\/script>/);
  assert.match(page, /<span class="muted" data-review-link>\/ Private preview<\/span>/);
  for (const [address, expected] of [
    ["https://preview.clauck.app/", "Review staging"],
    ["https://pr-89-preview.clauck.app/docs/#install", "Review PR #89"],
    ["file:///tmp/example/index.html", null], ["http://localhost:8787/", null],
    ["https://clauck.app/", null], ["https://pr-89-preview.clauck.app.example.invalid/", null],
    ["http://preview.clauck.app/", null], ["https://pr-1-preview.clauck.app:8090/", null]
  ]) {
    let link = null;
    const document = {
      querySelector: selector => {
        assert.equal(selector, "[data-review-link]");
        return {replaceChildren: (prefix, a) => { assert.equal(prefix, "/ "); link = a; }};
      },
      createElement: name => { assert.equal(name, "a"); return {}; },
    };
    runInNewContext(code, {location: new URL(address), document});
    if (expected === null) assert.equal(link, null);
    else {
      assert.equal(link.textContent, expected);
      assert.equal(link.href, "/_preview");
    }
  }
}
