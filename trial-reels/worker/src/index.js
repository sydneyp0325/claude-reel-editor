// Scheduled trial reel poster. post_trials.py `schedule` puts a job in the R2 bucket:
//   schedule/<id>.json  {id, trial, file, caption, graduation, at (UTC ISO), status: "pending", ...}
//   schedule/<id>.mp4   the trial reel
// Every minute the cron below moves each due job along:
//   pending    -> create an Instagram REELS container (trial_params) from a signed link to the mp4 -> processing
//   processing -> when Instagram has processed it, publish -> posted (permalink saved, mp4 deleted)
//   any error  -> failed (reason saved, mp4 kept so it can be rescheduled)
// post_trials.py `scheduled` reads the jobs back into each project and clears the finished ones.
//
// Secrets (wrangler secret put): IG_ACCESS_TOKEN, IG_USER_ID, MEDIA_SECRET. Var: PUBLIC_URL (this worker's URL).

const PREFIX = "schedule/";
const LINK_TTL = 3600; // seconds a media link stays valid for Meta
const MAX_PROCESSING_MS = 60 * 60 * 1000;

function graphBase(token) {
  return token.startsWith("IG") ? "https://graph.instagram.com/v27.0" : "https://graph.facebook.com/v27.0";
}

async function graph(env, method, path, { params = {}, body } = {}) {
  const q = new URLSearchParams({ ...params, access_token: env.IG_ACCESS_TOKEN });
  const r = await fetch(`${graphBase(env.IG_ACCESS_TOKEN)}/${path}?${q}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  let js;
  try { js = await r.json(); } catch { js = {}; }
  if (!r.ok || js.error) {
    const e = js.error || {};
    throw new Error(`Meta ${r.status}: ${e.message || JSON.stringify(js).slice(0, 200)} (code ${e.code}, subcode ${e.error_subcode})`);
  }
  return js;
}

async function hmac(secret, msg) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(msg));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function mediaLink(env, id) {
  const exp = Math.floor(Date.now() / 1000) + LINK_TTL;
  const s = await hmac(env.MEDIA_SECRET, `${id}.${exp}`);
  return `${env.PUBLIC_URL.replace(/\/$/, "")}/m/${id}.mp4?e=${exp}&s=${s}`;
}

async function saveJob(env, job) {
  job.updated = new Date().toISOString();
  await env.BUCKET.put(`${PREFIX}${job.id}.json`, JSON.stringify(job, null, 1), { httpMetadata: { contentType: "application/json" } });
}

async function step(env, job) {
  const ig = env.IG_USER_ID;
  if (job.status === "pending") {
    if (Date.parse(job.at) > Date.now()) return;
    if (!(await env.BUCKET.head(`${PREFIX}${job.id}.mp4`))) throw new Error("video missing from the bucket");
    const c = await graph(env, "POST", `${ig}/media`, {
      body: { media_type: "REELS", video_url: await mediaLink(env, job.id), caption: job.caption,
              trial_params: { graduation_strategy: job.graduation } },
    });
    job.container = c.id;
    job.status = "processing";
    job.processing_since = new Date().toISOString();
    await saveJob(env, job);
    return;
  }
  if (job.status === "processing") {
    const st = await graph(env, "GET", job.container, { params: { fields: "status_code,status" } });
    if (st.status_code === "ERROR" || st.status_code === "EXPIRED") throw new Error(`container ${st.status_code}: ${st.status}`);
    if (st.status_code !== "FINISHED") {
      if (Date.now() - Date.parse(job.processing_since) > MAX_PROCESSING_MS) throw new Error("Instagram did not finish processing within an hour");
      return;
    }
    const pub = await graph(env, "POST", `${ig}/media_publish`, { body: { creation_id: job.container } });
    const info = await graph(env, "GET", pub.id, { params: { fields: "permalink,timestamp" } });
    job.status = "posted";
    job.media_id = pub.id;
    job.permalink = info.permalink;
    job.posted_at = info.timestamp || new Date().toISOString();
    await saveJob(env, job);
    await env.BUCKET.delete(`${PREFIX}${job.id}.mp4`);
  }
}

async function run(env) {
  let cursor;
  do {
    const page = await env.BUCKET.list({ prefix: PREFIX, cursor });
    for (const o of page.objects) {
      if (!o.key.endsWith(".json")) continue;
      const obj = await env.BUCKET.get(o.key);
      if (!obj) continue;
      const job = await obj.json();
      if (job.status !== "pending" && job.status !== "processing") continue;
      try {
        await step(env, job);
      } catch (e) {
        job.status = "failed";
        job.error = String(e.message || e);
        await saveJob(env, job);
      }
    }
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);
}

async function serveMedia(env, request, url) {
  const m = url.pathname.match(/^\/m\/([A-Za-z0-9_-]+)\.mp4$/);
  if (!m) return new Response("not found", { status: 404 });
  const id = m[1], exp = Number(url.searchParams.get("e")), s = url.searchParams.get("s") || "";
  if (!exp || exp < Date.now() / 1000 || s !== (await hmac(env.MEDIA_SECRET, `${id}.${exp}`))) {
    return new Response("forbidden", { status: 403 });
  }
  const obj = await env.BUCKET.get(`${PREFIX}${id}.mp4`, { range: request.headers, onlyIf: request.headers });
  if (!obj) return new Response("not found", { status: 404 });
  const headers = new Headers({ "Content-Type": "video/mp4", "Accept-Ranges": "bytes", "ETag": obj.httpEtag });
  if (!("body" in obj)) return new Response(null, { status: 304, headers });
  const r = obj.range;
  if (r && request.headers.has("range")) {
    const start = r.offset ?? obj.size - r.suffix;
    const len = r.length ?? obj.size - start;
    headers.set("Content-Range", `bytes ${start}-${start + len - 1}/${obj.size}`);
    headers.set("Content-Length", String(len));
    return new Response(obj.body, { status: 206, headers });
  }
  headers.set("Content-Length", String(obj.size));
  return new Response(obj.body, { headers });
}

export default {
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(run(env));
  },
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health") {
      const configured = !!(env.IG_ACCESS_TOKEN && env.IG_USER_ID && env.MEDIA_SECRET && env.PUBLIC_URL);
      return Response.json({ ok: true, configured });
    }
    if (request.method === "GET" || request.method === "HEAD") return serveMedia(env, request, url);
    return new Response("not found", { status: 404 });
  },
};
