// Run on generated candidates only. All requests stay in this process.
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {resolve, join} from "node:path";
import {pathToFileURL} from "node:url";
import {createHash} from "node:crypto";
globalThis.fetch = () => { throw new Error("Unexpected outgoing request"); };

const root = resolve(process.argv[2]);
const digest = value => createHash("sha256").update(value).digest("hex");
const host = "local-preview.clauck.app";
const origin = "https://" + host;
const auth = name => ({access: {aud: name + "-review", getIdentity: async () => ({email: "local@example.invalid"})}});
const bind = name => ({PREVIEW_SURFACE: name, CHANNEL: "private-preview", PREVIEW_HOST: host,
  PREVIEW_AUD: name + "-review"});

async function open(name, edition) {
  const directory = join(root, edition + "-" + name);
  const lock = JSON.parse(await readFile(join(directory, "preview-lock.json"), "utf8"));
  assert.equal(lock.surface, name);
  assert.equal(lock.channel, "private-preview");
  assert.deepEqual(Object.keys(lock.files), ["cloudflare.config.ts", "index.mjs"]);
  for (const [file, hash] of Object.entries(lock.files)) {
    assert.equal(digest(await readFile(join(directory, file))), hash);
  }
  const config = await readFile(join(directory, "cloudflare.config.ts"), "utf8");
  assert.match(config, new RegExp('name: "clauck-' + name + '-preview"'));
  assert.match(config, /workersDev: false/);
  assert.match(config, /previewUrls: false/);
  assert.doesNotMatch(config, /assets:|routes:|triggers:|domains:/);
  const receipt = await readFile(join(root, edition, name === "site" ? "" : name, "release.json"));
  assert.equal(digest(receipt), lock.release);
  const worker = (await import(pathToFileURL(join(directory, "index.mjs")).href)).default;
  return {worker, name, id: lock.release, files: JSON.parse(receipt).files,
          path: name === "site" ? "/" : "/" + name + "/"};
}

let requests = 0;
async function call(item, path = item.path, opts = {}) {
  const {name, worker} = item;
  const {ctx = auth(name), env = bind(name), method = "GET", headers = {}, base = origin} = opts;
  const res = await worker.fetch(new Request(base + path, {method, headers}), env, ctx);
  ++requests;
  for (const key of ["cache-control", "cdn-cache-control", "cloudflare-cdn-cache-control"]) {
    assert.match(res.headers.get(key), /no-store/);
  }
  assert.equal(res.headers.get("access-control-allow-origin"), null);
  assert.equal(res.headers.get("referrer-policy"), "no-referrer");
  assert.equal(res.headers.get("x-content-type-options"), "nosniff");
  assert.equal(res.headers.get("set-cookie"), null);
  if (res.ok) {
    assert.equal(res.headers.get("X-Preview-Release"), item.id);
    assert.match(res.headers.get("content-security-policy"), /connect-src 'none'/);
  } else {
    assert.equal(res.headers.get("X-Preview-Release"), null);
    assert.equal(await res.text(), "");
  }
  return res;
}

async function exercise(item) {
  const {name, path} = item;
  const other = name === "site" ? "docs" : "site";
  const identity = getIdentity => ({ctx: {access: {aud: bind(name).PREVIEW_AUD, getIdentity}}});
  const denied = [{ctx: {}}, {ctx: null}, {ctx: auth(other)}, {ctx: auth("production")},
    {env: {}}, {env: bind(other)}, {env: {...bind(name), PREVIEW_AUD: ""}},
    {env: {...bind(name), CHANNEL: "production"}}, {base: "http://" + host},
    {base: "https://clauck.app", env: {...bind(name), PREVIEW_HOST: "clauck.app"}},
    {base: "https://branch-preview.clauck.app"}, {base: "https://preview.workers.dev"},
    {base: "https://storage.example.invalid"}, {base: origin + ".invalid"},
    identity(() => {throw new Error("expired");}), identity(() => null), identity(() => ({})),
    {ctx: {}, headers: {"Cf-Access-Jwt-Assertion": "fake", Authorization: "Bearer demo", Cookie: "session=fake"}}];
  for (const [key, pin] of Object.entries(item.files)) {
    const route = path + key;
    for (const opts of denied) assert.equal((await call(item, route, opts)).status, 403);
    assert.equal((await call(item, route, {ctx: {}, method: "HEAD"})).status, 403);
    const asset = await call(item, route);
    assert.equal(asset.status, 200);
    const data = Buffer.from(await asset.arrayBuffer());
    assert.equal(digest(data), pin);
    const head = await call(item, route, {method: "HEAD"});
    assert.equal(head.status, 200);
    assert.equal(Number(head.headers.get("Content-Length")), data.length);
    assert.equal(await head.text(), "");
    if (/\.(txt|json|py)$/.test(key)) {
      assert.equal(asset.headers.get("Content-Disposition"), 'attachment; filename="' + key + '"');
    }
    if (!key.endsWith(".mp4")) continue;
    for (const [range, start, end] of [["0-1",0,2], ["12-24",12,25], ["-9",data.length-9,data.length],
      ["9-",9,data.length], ["0-9999999",0,data.length]]) {
      const response = await call(item, route, {headers: {Range: "bytes=" + range}});
      assert.equal(response.status, 206);
      assert.equal(response.headers.get("Content-Range"), "bytes " + start + "-" + (end-1) + "/" + data.length);
      assert.deepEqual(Buffer.from(await response.arrayBuffer()), data.subarray(start, end));
    }
    for (const range of ["bytes=-0", "bytes=-", "bytes=4-2", "bytes=0-1,5-6", "bytes="+data.length+"-"]) {
      assert.equal((await call(item,route,{headers:{Range:range}})).status,416);
    }
    assert.equal((await call(item, route, {ctx:{},headers:{Range:"bytes=-1"}})).status,403);
  }
  for (const key of ["", "release.json", "preview-lock.json", "index.mjs", ".env", "scripts",
    "%2findex.html", "%00", "INDEX.HTML", "constructor", "__proto__", "title.json?redirect=1", "store/"]) {
    assert.equal((await call(item, path + key, {ctx: {}})).status,403);
    assert.equal((await call(item, path + key)).status,key ? 404 : 200);
  }
  assert.equal((await call(item, name === "site" ? "/docs/index.html" : "/index.html")).status,404);
  for (const method of ["POST", "PUT", "OPTIONS", "DELETE"]) {
    assert.equal((await call(item,path,{method})).status,405);
  }
}

const current = {}, former = {};
for (const name of ["site", "docs", "store"]) {
  current[name] = await open(name, "candidate");
  former[name] = await open(name, "previous");
  await exercise(current[name]);
  await exercise(former[name]);
  assert.notEqual(current[name].id, former[name].id);
}

const active = {...current};
async function check(choices) {
  for (const name of ["site", "docs", "store"]) {
    const selected = active[name];
    const rootResult = await call(selected);
    assert.equal(rootResult.headers.get("X-Preview-Release"),choices[name].id);
    for (const file of Object.keys(choices[name].files)) {
      const r = await call(selected,selected.path + file);
      assert.equal(digest(Buffer.from(await r.arrayBuffer())),choices[name].files[file]);
    }
    for (const key of ["title-tour.mp4", "label-tour.mp4", "reader-tour.mp4", "plant-tour.mp4"]) {
      const movie = selected.path + key;
      assert.equal((await call(selected,movie,{method:"HEAD"})).status,choices[name].files[key] ? 200 : 404);
    }
  }
}
await check(current);
for (const name of ["site", "docs", "store"]) {
  active[name] = former[name];
  await check({...current, [name]:former[name]});
  active[name] = current[name];
  await check(current);
}
console.log(JSON.stringify({requests, workers:6, independentRollbacks:3, outbound:0}));
