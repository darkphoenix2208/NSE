const intervals = ["1m", "5m", "15m", "30m", "1h", "1d", "1w", "1mo"];
const kinds = ["threshold", "percent", "percent_up", "percent_down", "volatility", "signal", "regime", "trend", "failure", "stale"];
const hosts = new Set(["fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com", "notify.windows.com"]);
const deviceId = "[a-f0-9]{32}";
const maxState = 24 * 1024 ** 2;
const noStore = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"};
const encoder = new TextEncoder();
const json = (value, status = 200) => Response.json(value, {status, headers: noStore});
const get = (kv, key, fallback) => kv.get(key, "json").then(value => value ?? fallback);

async function authorized(request, secret, cryptoApi) {
  const header = request.headers.get("Authorization");
  if (!secret || secret.length < 32 || !header || header.length > 256) return false;
  const [provided, expected] = await Promise.all([header, "Bearer " + secret].map(value =>
    cryptoApi.subtle.digest("SHA-256", encoder.encode(value))));
  if (cryptoApi.subtle.timingSafeEqual) return cryptoApi.subtle.timingSafeEqual(provided, expected);
  const left = new Uint8Array(provided), right = new Uint8Array(expected);
  return left.reduce((difference, byte, index) => difference | (byte ^ right[index]), 0) === 0;
}

async function limitedBody(request, limit) {
  const reader = request.body?.getReader();
  if (!reader) throw Error("Request body required");
  const chunks = [];
  let size = 0;
  while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    size += value.length;
    if (size > limit) {
      await reader.cancel();
      throw Error("Request exceeds size limit");
    }
    chunks.push(value);
  }
  return new Blob(chunks);
}

export function settings(raw) {
  if (!Array.isArray(raw.rules) || raw.rules.length > 16) throw Error("Up to 16 rules are supported");
  const ids = new Set();
  const rules = raw.rules.map(rule => {
    const {id, kind, interval, value, cooldown} = rule;
    if (!/^[a-f0-9]{32}$/.test(id) || ids.has(id) || !kinds.includes(kind) || !intervals.includes(interval) ||
        !Number.isInteger(cooldown) || cooldown < 5 || cooldown > 10080) throw Error("Invalid alert rule");
    if (["threshold", "percent", "percent_up", "percent_down", "volatility"].includes(kind) &&
        (!Number.isFinite(value) || value <= 0 || value > 1e8)) throw Error("Invalid alert threshold");
    ids.add(id);
    return {id, kind, interval, value, cooldown};
  });
  let subscription = null;
  if (raw.subscription) {
    const {endpoint, keys} = raw.subscription;
    if (typeof endpoint !== "string" || endpoint !== endpoint.trim()) throw Error("Invalid push endpoint");
    const url = new URL(endpoint);
    if (url.protocol !== "https:" || !hosts.has(url.host) || url.username || url.password || url.hash ||
        !url.pathname.replaceAll("/", "") || url.href.length > 2048 || endpoint.length > 2048 || !/^[A-Za-z0-9_-]{87}$/.test(keys?.p256dh) ||
        !/^[A-Za-z0-9_-]{22}$/.test(keys?.auth)) throw Error("Unsupported push subscription");
    subscription = {endpoint: url.href, keys: {p256dh: keys.p256dh, auth: keys.auth}};
  }
  return {rules, subscription};
}

async function privateApi(request, env, path) {
  const internal = path.startsWith("/internal/");
  if (!await authorized(request, internal ? env.JOB_TOKEN : env.RESEARCH_TOKEN, crypto))
    return json({detail: "Private dashboard. An access key is required."}, 401);
  const kv = env.STATE;
  if (path === "/api/config" && request.method === "GET")
    return json({mode: "cloud", vapidPublicKey: env.VAPID_PUBLIC_KEY || null});
  if (path === "/api/snapshot" && request.method === "GET")
    return new Response(await kv.get("snapshot", "stream") || JSON.stringify({instrument:"NIFTY 50", intervals: {}, failures: {}}),
      {headers: {...noStore, "Content-Type": "application/json"}});
  const device = path.match(new RegExp("^/api/device/(" + deviceId + ")$"))?.[1];
  if (device) {
    if (request.method === "GET") {
      const [config, history] = await Promise.all([
        get(kv, "device:" + device, {rules: [], subscription: null}), get(kv, "events:" + device, [])]);
      return json({rules: config.rules, enabled: !!config.subscription, history});
    }
    if (request.method === "PUT") {
      let config;
      try { config = settings(JSON.parse(await (await limitedBody(request, 16384)).text())); }
      catch { return json({detail: "Invalid settings or unsupported push endpoint."}, 422); }
      const existing = await kv.get("device:" + device);
      if (!existing && (await kv.list({prefix: "device:", limit: 8})).keys.length >= 8)
        return json({detail: "This deployment supports eight devices."}, 409);
      await kv.put("device:" + device, JSON.stringify(config));
      return json({saved: true});
    }
  }
  if (path === "/internal/devices" && request.method === "GET") {
    const listing = await kv.list({prefix: "device:", limit: 8});
    return json(await Promise.all(listing.keys.map(async entry => {
      const id = entry.name.slice(7);
      return {id, ...await get(kv, entry.name, {}), history: await get(kv, "events:" + id, [])};
    })));
  }
  const key = path.match(/^\/internal\/(snapshot|cache)$/)?.[1] ??
    path.match(new RegExp("^/internal/(events)/(" + deviceId + ")$"))?.slice(1).join(":");
  if (key && request.method === "GET") {
    const stream = await kv.get(key, "stream");
    return stream ? new Response(stream, {headers: noStore}) : json({detail: "Missing state"}, 404);
  }
  if (key && request.method === "PUT") {
    const capacity = key.startsWith("events:") ? 100000 : maxState;
    const length = request.headers.get("content-length");
    if (length !== null && (!/^\d+$/.test(length) || Number(length) > capacity))
      return json({detail: "State exceeds upload limit"}, 413);
    let stream = request.body;
    if (length === null || !stream) {
      try { stream = (await limitedBody(request, capacity)).stream(); }
      catch { return json({detail: "State exceeds upload limit"}, 413); }
    }
    await kv.put(key, stream);
    return json({saved: true});
  }
  return json({detail: "Route unavailable"}, 404);
}

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (!path.startsWith("/api/") && !path.startsWith("/internal/")) return env.ASSETS.fetch(request);
    const {success} = await env.THROTTLE.limit({key: request.headers.get("CF-Connecting-IP") || "unknown"});
    if (!success) return json({detail: "Rate limit reached"}, 429);
    try { return await privateApi(request, env, path); }
    catch (error) {
      console.error("state_io_failure", error.name);
      return json({detail: "State temporarily unavailable"}, 503);
    }
  },
};
