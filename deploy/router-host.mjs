// One gemini-free-router per Gemini key, in one service.
//
// The router itself serves one key. This host takes the key from each request (Authorization: Bearer <key>) and keeps
// a separate router, with its own quota ledger, for every key it has seen. So a key saved in the console for a new
// site needs nothing added on the server.
//
// Keys are held in memory only: never written to disk, never logged. A ledger file is named by a hash of its key.
// The port must stay on the private network: whoever can reach it can use a key they already have, nothing more, but
// there is no reason to expose it.
import { createHash } from "node:crypto";
import { serve } from "@hono/node-server";
import { loadConfig } from "gemini-free-router/dist/config.js";
import { createApp } from "gemini-free-router/dist/server.js";
import { createLogger, parseLogLevel } from "gemini-free-router/dist/log.js";

const CONFIG = process.env.ROUTER_CONFIG || "/config/router.yaml";
const DATA = process.env.ROUTER_DATA || "/data";
const PORT = parseInt(process.env.GFR_PORT || "8787", 10);
const HOST = process.env.GFR_HOST || "0.0.0.0";
const MAX_KEYS = 200;

const log = createLogger({ level: parseLogLevel(process.env.GFR_LOG, "warn") });
const routers = new Map(); // hash of the key -> { app, ledger }

function routerFor(key) {
  const id = createHash("sha256").update(key).digest("hex").slice(0, 16);
  let router = routers.get(id);
  if (router) return router;
  if (routers.size >= MAX_KEYS) return null;
  const cfg = loadConfig(CONFIG);
  cfg.ledger_path = `${DATA}/ledger-${id}.sqlite`;
  cfg.auth = undefined; // the bearer token is the Gemini key itself, checked by Google
  router = createApp({ cfg, apiKey: key, logger: log });
  routers.set(id, router);
  return router;
}

const answer = (status, body) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function handle(request, env) {
  if (new URL(request.url).pathname === "/healthz") return answer(200, { ok: true, keys: routers.size });
  const key = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "").trim();
  if (key.length < 20) return answer(401, { error: { message: "send a Gemini API key as the bearer token" } });
  const router = routerFor(key);
  if (!router) return answer(503, { error: { message: "too many different keys for one router" } });
  return router.app.fetch(request, env);
}

const server = serve({ fetch: handle, port: PORT, hostname: HOST }, (info) => {
  console.log(`router host listening on ${info.address}:${info.port}`);
});

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    for (const { ledger } of routers.values()) ledger.close();
    server.close();
    process.exit(0);
  });
}
