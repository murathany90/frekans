import { MAX_RAW_RANGE_SECONDS, RETENTION_SECONDS } from "./constants";
import type { Env, FrequencyStoreApi } from "./types";

interface ExecutionContextLike {
  waitUntil(promise: Promise<unknown>): void;
}

function allowedOrigins(env: Env): Set<string> {
  return new Set((env.ALLOWED_ORIGINS || "").split(",").map((origin) => origin.trim()).filter(Boolean));
}

function isLocalDevOrigin(origin: string, env: Env): boolean {
  if (env.ENVIRONMENT !== "development") return false;
  try {
    const url = new URL(origin);
    return url.hostname === "localhost" || url.hostname === "127.0.0.1";
  } catch {
    return false;
  }
}

function corsOrigin(request: Request, env: Env): string | null | "denied" {
  const origin = request.headers.get("Origin");
  if (!origin) return null;
  if (allowedOrigins(env).has(origin) || isLocalDevOrigin(origin, env)) return origin;
  return "denied";
}

function baseHeaders(origin: string | null): Headers {
  const headers = new Headers({
    "X-Content-Type-Options": "nosniff",
    Vary: "Origin"
  });
  if (origin) headers.set("Access-Control-Allow-Origin", origin);
  return headers;
}

function jsonResponse(body: unknown, init: ResponseInit & { origin?: string | null; cacheControl?: string } = {}): Response {
  const headers = baseHeaders(init.origin ?? null);
  headers.set("Content-Type", "application/json; charset=utf-8");
  headers.set("Cache-Control", init.cacheControl || "no-store");
  if (init.headers) new Headers(init.headers).forEach((value, key) => headers.set(key, value));
  return new Response(JSON.stringify(body), { ...init, headers });
}

function parseDateMs(value: string | null): number | null {
  const match = value?.match(/^(\d{4}-\d{2}-\d{2})T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,3})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/);
  if (!match || !value) return null;
  const midnight = Date.parse(match[1] + "T00:00:00Z");
  if (!Number.isFinite(midnight) || new Date(midnight).toISOString().slice(0, 10) !== match[1]) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function parseRangeSeconds(value: string | null): number | null {
  if (value === null || value === "24h") return RETENTION_SECONDS;
  if (value === "15m") return 15 * 60;
  if (value === "1h") return 3600;
  if (value === "6h") return 6 * 3600;
  return null;
}

function hasUnexpectedParameters(params: URLSearchParams, allowed: string[]): boolean {
  const seen = new Set<string>();
  for (const key of params.keys()) {
    if (seen.has(key) || !allowed.includes(key)) return true;
    seen.add(key);
  }
  return false;
}

async function maybeCache(
  request: Request,
  origin: string | null,
  responseFactory: () => Promise<Response>,
  ctx?: ExecutionContextLike
): Promise<Response> {
  if (request.method !== "GET" || new URL(request.url).pathname.includes("/delta") || typeof caches === "undefined") {
    return responseFactory();
  }
  const cache = caches.default;
  const cached = await cache.match(request);
  if (cached) {
    const headers = new Headers(cached.headers);
    headers.set("Vary", "Origin");
    if (origin) headers.set("Access-Control-Allow-Origin", origin);
    else headers.delete("Access-Control-Allow-Origin");
    return new Response(cached.body, {
      status: cached.status,
      statusText: cached.statusText,
      headers
    });
  }
  const response = await responseFactory();
  if (response.ok && ctx) ctx.waitUntil(cache.put(request, response.clone()));
  return response;
}

export async function handleApiRequest(
  request: Request,
  store: FrequencyStoreApi,
  env: Env,
  ctx?: ExecutionContextLike
): Promise<Response> {
  const origin = corsOrigin(request, env);
  if (origin === "denied") {
    return jsonResponse({ error: "origin-not-allowed" }, { status: 403 });
  }
  if (request.method === "OPTIONS") {
    const headers = baseHeaders(origin);
    headers.set("Access-Control-Allow-Methods", "GET, OPTIONS");
    headers.set("Access-Control-Allow-Headers", "Content-Type, Accept");
    headers.set("Access-Control-Max-Age", "86400");
    return new Response(null, { status: 204, headers });
  }
  if (request.method !== "GET") {
    return jsonResponse({ error: "method-not-allowed" }, { status: 405, origin });
  }

  const url = new URL(request.url);
  if (url.pathname === "/health") {
    return maybeCache(
      request,
      origin,
      async () => jsonResponse({ service: "gridfreq-live-api", worker: "ok", ...(await store.getHealth()) }, { origin, cacheControl: "public, max-age=15" }),
      ctx
    );
  }
  if (url.pathname === "/v1/live/status") {
    return maybeCache(request, origin, async () => jsonResponse(await store.getStatus(), { origin, cacheControl: "public, max-age=15" }), ctx);
  }
  if (url.pathname === "/v1/live/series") {
    const params = url.searchParams;
    const resolution = params.get("resolution") ?? "60s";
    if (resolution !== "1s" && resolution !== "60s") {
      return jsonResponse({ error: "invalid-resolution" }, { status: 400, origin });
    }
    const now = Date.now();
    if (resolution === "1s") {
      const fromMs = parseDateMs(params.get("from"));
      const toMs = parseDateMs(params.get("to"));
      if (fromMs === null || toMs === null || toMs <= fromMs) {
        return jsonResponse({ error: "invalid-from-to" }, { status: 400, origin });
      }
      if (hasUnexpectedParameters(params, ["resolution", "from", "to"])) {
        return jsonResponse({ error: "invalid-parameters" }, { status: 400, origin });
      }
      if (toMs - fromMs > MAX_RAW_RANGE_SECONDS * 1000) {
        return jsonResponse({ error: "range-too-large" }, { status: 400, origin });
      }
      const retainedFrom = Math.max(fromMs, now - RETENTION_SECONDS * 1000);
      const retainedTo = Math.min(toMs, now + 60_000);
      if (retainedFrom > retainedTo) return jsonResponse([], { origin });
      params.set("from", new Date(fromMs).toISOString());
      params.set("to", new Date(toMs).toISOString());
      params.sort();
      return maybeCache(new Request(url, request), origin, async () => jsonResponse(await store.getRawSeries(retainedFrom, retainedTo), { origin, cacheControl: "public, max-age=60" }), ctx);
    }
    if (hasUnexpectedParameters(params, ["resolution", "range"])) {
      return jsonResponse({ error: "invalid-parameters" }, { status: 400, origin });
    }
    const rangeSeconds = parseRangeSeconds(params.get("range"));
    if (rangeSeconds === null) return jsonResponse({ error: "invalid-range" }, { status: 400, origin });
    const toMs = now;
    const fromMs = toMs - rangeSeconds * 1000;
    params.set("resolution", "60s");
    if (!params.has("range")) params.set("range", "24h");
    params.sort();
    return maybeCache(new Request(url, request), origin, async () => jsonResponse(await store.getMinuteSeries(fromMs, toMs), { origin, cacheControl: "public, max-age=30" }), ctx);
  }
  if (url.pathname === "/v1/live/delta") {
    const cursor = url.searchParams.get("after");
    const after = Number(cursor);
    if (cursor === null || !/^\d{1,16}$/.test(cursor) || !Number.isSafeInteger(after) ||
        hasUnexpectedParameters(url.searchParams, ["after"])) {
      return jsonResponse({ error: "invalid-after" }, { status: 400, origin });
    }
    // Cursor zero is the documented bootstrap value. Limit catch-up to one hour.
    if (after > Date.now() + 60_000) return jsonResponse([], { origin });
    return jsonResponse(await store.getDelta(after), { origin, cacheControl: "no-store" });
  }
  return jsonResponse({ error: "not-found" }, { status: 404, origin });
}
