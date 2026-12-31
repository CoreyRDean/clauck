// assemble.py replaces the manifest once, after the reviewed tree matches.
const release = /* APPROVED_PREVIEW */ null;
const policy = {
  "Cache-Control": "private, no-store, max-age=0",
  "CDN-Cache-Control": "no-store",
  "Cloudflare-CDN-Cache-Control": "no-store",
  "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; media-src 'self'; connect-src 'none'; worker-src 'none'; frame-src 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'none'; base-uri 'none'",
  "Cross-Origin-Resource-Policy": "same-origin",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "X-Robots-Tag": "noindex, nofollow, noarchive",
};
function reject(status, extra = {}) {
  return new Response(null, {status, headers: {...policy, ...extra}});
}

async function authorized(url, env, ctx) {
  if (!release || !env || env.CHANNEL !== "private-preview" ||
      env.PREVIEW_SURFACE !== release.surface ||
      typeof env.PREVIEW_HOST !== "string" ||
      !/^(?:[a-z0-9]+(?:-[a-z0-9]+)*-)?preview\.clauck\.app$/.test(env.PREVIEW_HOST) ||
      url.origin !== "https://" + env.PREVIEW_HOST ||
      (release.surface === "bundle" && release.hostname !== env.PREVIEW_HOST) ||
      !ctx?.access || typeof env.PREVIEW_AUD !== "string" ||
      !env.PREVIEW_AUD.trim() || ctx.access.aud !== env.PREVIEW_AUD) return false;
  // Cloudflare enforces the reviewer policy. Never trust a submitted header or cookie.
  try {
    const identity = await ctx.access.getIdentity();
    return typeof identity?.email === "string" && identity.email.trim().length > 0;
  } catch {
    return false;
  }
}

// Media players may request a prefix or suffix and seek later.
function interval(header, size) {
  const match = /^bytes=([0-9]*)-([0-9]*)$/.exec(header);
  if (!match || !(match[1] || match[2])) return null;
  const first = match[1] ? Number(match[1]) : Math.max(0, size - Number(match[2]));
  const last = match[1] && match[2] ? Math.min(size - 1, Number(match[2])) : size - 1;
  return first <= last ? [first, last] : null;
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (!await authorized(url, env, ctx)) return reject(403);
    if (request.method !== "GET" && request.method !== "HEAD") {
      return reject(405, {Allow: "GET, HEAD"});
    }
    if (url.search) return reject(404);
    const bundle = release.surface === "bundle";
    let page = release;
    let name;
    if (bundle && (url.pathname === "/_preview" || url.pathname === "/_preview.css")) {
      page = release.index;
      name = url.pathname === "/_preview" ? "index.html" : "preview.css";
    } else {
      if (bundle) {
        if (!release.surfaces) return reject(503, {"Retry-After": "30"});
        const key = url.pathname.startsWith("/docs/") ? "docs" :
          url.pathname.startsWith("/store/") ? "store" : "site";
        page = release.surfaces[key];
      }
      const prefix = page.surface === "site" ? "/" : "/" + page.surface + "/";
      if (!url.pathname.startsWith(prefix)) return reject(404);
      name = url.pathname.slice(prefix.length) || "index.html";
    }
    if (!Object.prototype.hasOwnProperty.call(page.files, name)) return reject(404);
    const file = page.files[name];
    const headers = {...policy, "Content-Type": file.type, "X-Preview-Release": page.id};
    if (bundle) {
      headers["X-Clauck-Revision"] = release.revision;
      headers["X-Clauck-Status"] = release.state;
      headers["X-Clauck-Receipt"] = release.id;
    }
    if (file.download) headers["Content-Disposition"] = 'attachment; filename="' + name + '"';
    let status = 200;
    let first = 0, last = file.size - 1;
    if (file.type === "video/mp4") {
      headers["Accept-Ranges"] = "bytes";
      const range = request.headers.get("Range");
      if (range !== null && request.method === "GET") {
        const span = interval(range, file.size);
        if (!span) return reject(416, {"Content-Range": "bytes */" + file.size});
        [first, last] = span;
        status = 206;
        headers["Content-Range"] = "bytes " + first + "-" + last + "/" + file.size;
      }
    }
    headers["Content-Length"] = String(last - first + 1);
    let body = null;
    if (request.method === "GET") {
      const encoded = bundle ? release.blobs[file.pin] : file.data;
      // Decode only the complete triples that contain the requested interval.
      const offset = Math.floor(first / 3);
      const bytes = atob(encoded.slice(4 * offset, 4 * Math.ceil((last + 1) / 3)));
      const start = first - offset * 3;
      body = new Uint8Array(last - first + 1);
      for (let i = 0; i < body.length; i++) body[i] = bytes.charCodeAt(start + i);
    }
    return new Response(body, {status, headers});
  }
};
