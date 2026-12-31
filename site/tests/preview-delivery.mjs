// Local Worker API calls only, with synthetic Cloudflare Access outcomes.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {join, resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';

globalThis.fetch = () => { throw Error("Unexpected network request"); };
const root = resolve(process.argv[2]);
let requests = 0;
async function fixture(file, pr) {
  const worker = (await import(pathToFileURL(join(root,file+".mjs")))).default;
  const host = (pr ? "pr-"+pr+"-" : "") + "preview.clauck.app";
  const env = {PREVIEW_HOST:host, PREVIEW_SURFACE:"bundle", PREVIEW_AUD:file, CHANNEL:"private-preview"};
  const ctx = {access: {aud:file, getIdentity: async () => ({email:"test@example.invalid"})}};
  return async (path, overrides={}) => {
    requests++;
    const url = 'https://'+(overrides.host||host)+path;
    const req = new Request(url,{method:overrides.method || "GET", headers:overrides.headers});
    const res = await worker.fetch(req,{...env,...overrides.env},overrides.ctx ?? ctx);
    assert.ok(res.headers.get("Cache-Control").includes("no-store"));
    assert.match(res.headers.get("Content-Security-Policy"),/worker-src 'none'/);
    assert.match(res.headers.get("Content-Security-Policy"),/connect-src 'none'/);
    assert.equal(res.headers.get("Access-Control-Allow-Origin"),null);
    return res;
  };
}
const digest = raw => createHash("sha256").update(raw).digest("hex");
for (const [file,pr,revision,state] of [
  ["pr41",41,"a","ready"],["other",42,"b","ready"],
  ["wait",41,"a","waiting"],["failed",41,"c","failed"],
  ["back",null,"","rollback"],["test",null,"","ready"]
]) {
  const call = await fixture(file,pr);
  const index = await call("/_preview");
  assert.equal(index.status,200);
  assert.equal(index.headers.get("X-Clauck-Status"),state);
  const commit = index.headers.get("X-Clauck-Revision");
  if (revision) assert.equal(commit,revision.repeat(40));
  else assert.match(commit,/^local-[a-f0-9]{64}$/);
  const text = await index.text();
  assert.ok(text.includes(commit));
  assert.ok(!text.includes("test@example.invalid"));
  const serving = ["ready","rollback"].includes(state);
  assert.equal(text.includes('href="/store/"'),serving);
  assert.equal((await call("/_preview.css")).status,200);
  assert.equal((await call("/",{method:"POST"})).status,405);
  const alternate = (pr===41?"pr-42-":"pr-41-")+"preview.clauck.app";
  for (const path of ["/","/_preview","/_preview.css","/docs/","/store/","/docs/reader-exercise.zip","/docs/plant-tour.mp4","/store/store.js"]) {
    for (const opt of [{ctx:{}},{host:alternate},{host:alternate,env:{PREVIEW_HOST:alternate}},
      {host:"test.workers.dev"},{env:{CHANNEL:"production"}},{env:{PREVIEW_AUD:"other-app"}},
      {ctx:{access:{aud:file,getIdentity:async()=>{throw Error("expired");}}}},
      {ctx:{access:{aud:file,getIdentity:async()=>({})}}},
      {ctx:{},headers:{"Cf-Access-Jwt-Assertion":"untrusted",Cookie:"CF_Authorization=untrusted",Range:"bytes=0-2"}}]) {
      const denied=await call(path,opt);
      assert.equal(denied.status,403);
      assert.equal(await denied.text(),"");
      assert.equal(denied.headers.get("X-Clauck-Revision"),null);
    }
  }
  if (!serving) {
    for(const p of ["/","/docs/","/store/","/docs/title.json"]) assert.equal((await call(p)).status,503);
    continue;
  }
  for(const scope of ["","docs/","store/"]) {
    const files=JSON.parse(await readFile(join(root,"basic",scope,"release.json")));
    for (let [name,sha] of Object.entries(files.files)) {
      const path="/"+scope+(name==="index.html"?"":name);
      const head=await call(path,{method:"HEAD"});
      assert.equal(head.status,200);
      assert.equal((await head.arrayBuffer()).byteLength,0);
      const response=await call(path);
      assert.equal(response.status,200);
      assert.equal(response.headers.get("X-Clauck-Revision"),commit);
      const bytes=Buffer.from(await response.arrayBuffer());
      assert.equal(digest(bytes),sha);
      assert.equal(Number(head.headers.get("Content-Length")),bytes.length);
      if(name.endsWith(".mp4")) {
        for(const [a,b] of [[0,0],[1,3],[8,21],[377,2113],[bytes.length-27,bytes.length-1]]) {
          const r=await call(path,{headers:{Range:"bytes="+a+"-"+b}});
          assert.equal(r.status,206);
          assert.deepEqual(Buffer.from(await r.arrayBuffer()),bytes.subarray(a,b+1));
        }
      }
    }
  }
  for(const p of ["/.env","/docs/release.json","/constructor","/index.html?next=x","/docs/%2Ftitle.json","/api","/_preview/","/store/constructor"]) {
    assert.equal((await call(p)).status,404);
  }
}
console.log(requests,"isolated Worker requests passed");
