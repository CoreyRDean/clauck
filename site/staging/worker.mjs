// assemble.py replaces the manifest once, after the reviewed tree matches.
const release = /* APPROVED_PREVIEW */ null;
const policy = {
  "Cache-Control": "private, no-store, max-age=0",
  "CDN-Cache-Control": "no-store",
  "Cloudflare-CDN-Cache-Control": "no-store",
  "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; media-src 'self'; connect-src 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'none'; base-uri 'none'",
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
    const prefix = release.surface === "site" ? "/" : "/" + release.surface + "/";
    if (url.search || !url.pathname.startsWith(prefix)) return reject(404);
    const name = url.pathname.slice(prefix.length) || "index.html";
    if (!Object.prototype.hasOwnProperty.call(release.files, name)) return reject(404);
    const file = release.files[name];
    const headers = {...policy, "Content-Type": file.type, "X-Preview-Release": release.id};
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
      const bytes = atob(file.data);
      body = new Uint8Array(last - first + 1);
      for (let i = 0; i < body.length; i++) body[i] = bytes.charCodeAt(first + i);
    }
    return new Response(body, {status, headers});
  }
};
