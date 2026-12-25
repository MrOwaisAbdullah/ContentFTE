// Site create/update actions write the automation level as the full set of keys the scheduler reads.
import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

class Redirect extends Error {
  url: string;
  constructor(url: string) {
    super(`redirect ${url}`);
    this.url = url;
  }
}
class EngineError extends Error {}

const posted: Array<Record<string, any>> = [];
const engineCalls: { path: string; method: string; json?: Record<string, any> }[] = [];
const putSettings: Array<Record<string, any>> = [];
let sites: Array<Record<string, any>> = [];
let role = "owner";
const aiCalls: Array<Record<string, any> | undefined> = [];

mock.module("next/cache", { namedExports: { revalidatePath: () => {} } });
mock.module("@/lib/flash-redirect", {
  namedExports: {
    redirect: (url: string) => {
      throw new Redirect(url);
    },
  },
});
mock.module("@/lib/guard", {
  namedExports: { requireOperator: async () => {}, requireRole: async () => {} },
});
mock.module("@/lib/session", {
  namedExports: {
    currentUser: async () => ({ name: "operator", role }),
    requireSession: async () => ({ name: "operator", role: "owner" }),
  },
});
mock.module("@/lib/instances", {
  namedExports: { removeInstance: async () => {}, saveInstance: async () => {}, setCurrentInstance: async () => {} },
});
mock.module("@/lib/engine", {
  namedExports: {
    EngineError,
    clearEngineCache: () => {},
    engine: async (path: string, init?: { method?: string; json?: Record<string, any> }) => {
      if (path.startsWith("/assistant-keys")) {
        engineCalls.push({ path, method: init?.method || "GET", json: init?.json });
        if (init?.json?.site_slug === "gone") throw new EngineError("site 'gone' not found");
        return { key: "cfta_once", id: 4 };
      }
      if (path.startsWith("/engines") || path.endsWith("/test-delivery")) {
        engineCalls.push({ path, method: init?.method || "GET", json: init?.json });
        return {};
      }
      if (init?.method === "PUT" && path === "/platform/settings") {
        putSettings.push(init.json!);
        return {};
      }
      if (path === "/sites" && !init?.method) return { sites };
      if (init?.method === "POST" && path === "/sites") {
        posted.push(init.json!);
        return { created: true };
      }
      if (path.endsWith("/test-ai")) {
        aiCalls.push(init?.json);
        return { ok: true, message: "ok", checks: [] };
      }
      return {};
    },
    engineUnredacted: async () => ({ sites }),
  },
});

const actions = await import("../actions/instances.ts");

function form(fields: Record<string, string>): FormData {
  const f = new FormData();
  for (const [k, v] of Object.entries(fields)) f.set(k, v);
  return f;
}

async function landing(p: Promise<unknown>): Promise<string> {
  try {
    await p;
  } catch (e) {
    if (e instanceof Redirect) return e.url;
    throw e;
  }
  assert.fail("no redirect");
}

beforeEach(() => {
  posted.length = 0;
  sites = [];
});

test("a new site defaults to drafts-for-review and opens its guided setup", async () => {
  const url = await landing(
    actions.createSiteAction({}, form({ slug: "acme", name: "Acme", base_url: "acme.test/", site_type: "wordpress" })),
  );
  assert.match(url, /^\/sites\/acme\/setup\?step=connect&ok=/);
  assert.equal((posted[0] as unknown as { base_url: string }).base_url, "https://acme.test");
  const s = posted[0].settings;
  assert.deepEqual(s.scheduler, { enabled: true });
  assert.equal(s.require_approval, true);
  assert.equal(s.auto_publish, false);
  assert.equal(s.publish_mode, "draft");
});

test("a problem with a new site is returned, so the form keeps what was typed", async () => {
  sites = [{ slug: "acme", settings: {} }];
  const add = async (fields: Record<string, string>) => (await actions.createSiteAction({}, form(fields))).err ?? "";
  assert.match(await add({ slug: "acme", base_url: "https://other.test" }), /already have a site/);
  assert.match(await add({ slug: "ok", base_url: "" }), /address/);
  assert.match(await add({ slug: "ok", base_url: "javascript:alert(1)" }), /address/);
  assert.match(await add({ slug: "-Bad", base_url: "https://a.test" }), /short ID/);
  assert.equal(posted.length, 0, "an existing site is never overwritten");
});

test("the guided setup goes to the next step after a save and stays after a problem", async () => {
  sites = [{ slug: "acme", settings: {} }];
  const save = (fields: Record<string, string>) =>
    landing(actions.updateSiteSettingsAction(form({ slug: "acme", setup_step: "voice", setup_next: "images", ...fields })));
  assert.equal(await save({ _groups: "content", brand_voice_prompt: "Plain" }), "/sites/acme/setup?step=images&ok=Saved.");
  assert.match(await save({ base_url: "nope" }), /^\/sites\/acme\/setup\?step=voice&err=/);
  assert.match(await save({ setup_next: "//evil.test", _groups: "content" }), /^\/sites\/acme\/settings/);
});

test("saving a level writes scheduler + approval + auto-publish together", async () => {
  sites = [{ slug: "acme", settings: { scheduler: { enabled: false, buffer: 2 } } }];
  await landing(
    actions.updateSiteSettingsAction(
      form({ slug: "acme", _groups: "cadence", automation: "autopilot", posting_frequency: "weekly" }),
    ),
  );
  const s = posted[0].settings;
  assert.deepEqual(s.scheduler, { enabled: true });
  assert.equal(s.require_approval, false);
  assert.equal(s.auto_publish, true);
  assert.equal(s.posting_frequency, "weekly");
});

test("the AI & limits tab saves an own connection, blank limits go back to the default, pooled clears the keys", async () => {
  sites = [{ slug: "acme", settings: { ai: { gemini_base_url: "http://old:8787/v1" }, limits: { articles_per_month: 5 } } }];
  await landing(
    actions.updateSiteSettingsAction(
      form({
        slug: "acme",
        _groups: "ai limits budget",
        ai_mode: "own",
        ai_gemini_base_url: "http://router-2:8787/v1",
        ai_gemini_api_key: "",
        limit_articles_per_month: "",
        limit_requests_per_minute: "60",
        budget_monthly_usd: "12.5",
      }),
    ),
  );
  const s = posted[0].settings;
  assert.equal(s.ai.gemini_base_url, "http://router-2:8787/v1");
  assert.ok(!("gemini_api_key" in s.ai) || s.ai.gemini_api_key === undefined, "a blank secret keeps the stored one");
  assert.equal(s.limits.articles_per_month, null, "blank removes the site's own limit");
  assert.equal(s.limits.requests_per_minute, 60);
  assert.equal(s.budget.monthly_usd, 12.5);

  posted.length = 0;
  await landing(actions.updateSiteSettingsAction(form({ slug: "acme", _groups: "ai", ai_mode: "pooled" })));
  assert.deepEqual(posted[0].settings.ai, { gemini_base_url: null, gemini_api_key: null, router_token: null });
});

test("Shared services: typed keys go up, blank secrets are kept, Remove clears, a blank value is cleared", async () => {
  putSettings.length = 0;
  const f = form({ TAVILY_API_KEY: "", OPENROUTER_API_KEY: "", CLOUDFLARE_ACCOUNT_ID: "acct" });
  f.append("clear_setting", "OPENROUTER_API_KEY");
  const url = await landing(actions.saveEngineSettingsAction(f));
  assert.match(url, /^\/engine\?ok=/);
  const { values, clear } = putSettings[0];
  assert.ok(!("TAVILY_API_KEY" in values), "a blank secret is not sent, so the saved one is kept");
  assert.ok(clear.includes("OPENROUTER_API_KEY"));
  assert.equal(values.CLOUDFLARE_ACCOUNT_ID, "acct");
});

test("the picture service saved from the setup returns to its pictures step, and nowhere else", async () => {
  const save = (setup_slug: string) => landing(actions.saveEngineSettingsAction(form({ CLOUDFLARE_ACCOUNT_ID: "a", setup_slug })));
  assert.match(await save("acme"), /^\/sites\/acme\/setup\?step=images&ok=/);
  assert.match(await save("../evil"), /^\/engine\?ok=/);
});

test("a website that is not WordPress: the address and secret are saved, kept when blank, and can be removed", async () => {
  sites = [{ slug: "own", settings: {}, secrets_set: {} }];
  const save = (fields: Record<string, string>) => landing(actions.updateSiteSettingsAction(form({ slug: "own", _groups: "delivery", ...fields })));
  assert.match(await save({ delivery_webhook_url: "http://own.test/hook" }), /err=.*https/);
  assert.equal(posted.length, 0);
  await save({ delivery_webhook_url: "https://own.test/hook", delivery_secret: "s" });
  assert.deepEqual(posted[0].settings.delivery, { webhook_url: "https://own.test/hook", secret: "s" });
  await save({ delivery_webhook_url: "", delivery_secret: "" });
  assert.deepEqual(posted[1].settings.delivery, {}, "blank keeps what is stored");
  await save({ delivery_webhook_url: "", clear_secret: "delivery_secret" });
  assert.deepEqual(posted[2].settings.delivery, { secret: null });
});

test("a test message to a website needs the owner role", async () => {
  role = "editor";
  assert.match((await actions.testSiteDeliveryAction("own", "https://own.test/hook", "s")).error ?? "", /owner role/);
  role = "owner";
  engineCalls.length = 0;
  await actions.testSiteDeliveryAction("own", " https://own.test/hook ", "s");
  assert.equal(engineCalls.at(-1)?.path, "/sites/own/test-delivery");
  assert.deepEqual(engineCalls.at(-1)?.json, { webhook_url: "https://own.test/hook", secret: "s" });
});

test("Create engine: needs a name and a kind, then posts both", async () => {
  engineCalls.length = 0;
  assert.match(await landing(actions.createEngineAction(form({ engine_type: "saas" }))), /^\/engine\?err=/);
  assert.match(await landing(actions.createEngineAction(form({ engine_name: "X" }))), /^\/engine\?err=/);
  assert.equal(engineCalls.length, 0);
  const url = await landing(actions.createEngineAction(form({ engine_name: "Client sites", engine_type: "saas" })));
  assert.match(url, /^\/engine\?ok=/);
  assert.deepEqual(engineCalls[0], { path: "/engines", method: "POST", json: { name: "Client sites", kind: "saas" } });
});

test("Save engine: a typed key goes up, blank keeps it, Remove clears it, blank limits are removed, a bad router is refused", async () => {
  engineCalls.length = 0;
  await landing(
    actions.updateEngineAction(
      form({ engine_slug: "client-sites", gemini_base_url: "", gemini_api_key: "AIza-x", articles_per_month: "30", requests_per_minute: "", monthly_usd: "20" }),
    ),
  );
  const s = engineCalls[0].json!.settings;
  assert.equal(engineCalls[0].path, "/engines/client-sites");
  assert.equal(s.ai.gemini_api_key, "AIza-x");
  assert.equal(s.limits.articles_per_month, 30);
  assert.equal(s.limits.requests_per_minute, null);
  assert.equal(s.budget.monthly_usd, 20);

  engineCalls.length = 0;
  await landing(actions.updateEngineAction(form({ engine_slug: "client-sites", gemini_base_url: "", gemini_api_key: "" })));
  assert.ok(!("gemini_api_key" in engineCalls[0].json!.settings.ai), "blank keeps the stored key");
  engineCalls.length = 0;
  await landing(actions.updateEngineAction(form({ engine_slug: "client-sites", gemini_base_url: "", clear_key: "1" })));
  assert.equal(engineCalls[0].json!.settings.ai.gemini_api_key, null);

  engineCalls.length = 0;
  assert.match(await landing(actions.updateEngineAction(form({ engine_slug: "a", gemini_base_url: "ftp://x" }))), /^\/engine\?err=/);
  assert.equal(engineCalls.length, 0);
});

test("Save engine: its own Tavily/OpenRouter/Discord go up, blank keeps, Remove clears, own-keys sends no AI or limits", async () => {
  engineCalls.length = 0;
  await landing(
    actions.updateEngineAction(
      form({
        engine_slug: "mine",
        svc_tavily_api_key: "tvly-x",
        svc_openrouter_api_key: "",
        clear_svc_discord_webhook_url: "1",
        svc_cloudflare_account_id: "acc1",
      }),
    ),
  );
  const s = engineCalls[0].json!.settings;
  assert.equal(s.services.tavily_api_key, "tvly-x");
  assert.ok(!("openrouter_api_key" in s.services), "blank keeps the saved key");
  assert.equal(s.services.discord_webhook_url, null);
  assert.equal(s.services.cloudflare_account_id, "acc1");
  assert.ok(!("ai" in s) && !("limits" in s) && !("budget" in s), "an own-keys engine has no AI or limit fields");
});

test("Delete engine calls DELETE; a site can be assigned to an engine and moved off it", async () => {
  engineCalls.length = 0;
  await landing(actions.deleteEngineAction(form({ engine_slug: "client-sites" })));
  assert.deepEqual(engineCalls[0], { path: "/engines/client-sites", method: "DELETE", json: undefined });

  sites = [{ slug: "acme", settings: { engine: { slug: "old" } } }];
  posted.length = 0;
  await landing(actions.updateSiteSettingsAction(form({ slug: "acme", _groups: "engine", engine_slug: "client-sites" })));
  assert.equal(posted[0].settings.engine.slug, "client-sites");
  posted.length = 0;
  await landing(actions.updateSiteSettingsAction(form({ slug: "acme", _groups: "engine", engine_slug: "" })));
  assert.equal(posted[0].settings.engine.slug, null);

  posted.length = 0;
  await landing(actions.createSiteAction({}, form({ slug: "new-site", base_url: "https://n.test", engine_slug: "client-sites" })));
  assert.deepEqual(posted[0].settings.engine, { slug: "client-sites" });
});

test("person_approves is saved with Autopilot, keeps the group's other keys, and is untouched otherwise", async () => {
  sites = [{ slug: "acme", settings: { content_rules: { mode: "block", client_site: true, allowed_domains: ["a.test"] } } }];
  const save = (fields: Record<string, string>) =>
    landing(actions.updateSiteSettingsAction(form({ slug: "acme", _groups: "cadence", ...fields })));

  await save({ automation: "autopilot", person_approves: "0" });
  assert.deepEqual(posted[0].settings.content_rules, {
    mode: "block",
    client_site: true,
    allowed_domains: ["a.test"],
    person_approves: false,
  });

  for (const fields of [
    { automation: "review", person_approves: "0" },
    { automation: "off", person_approves: "1" },
    { automation: "autopilot" },
  ] as Record<string, string>[]) {
    posted.length = 0;
    await save(fields);
    assert.ok(!("content_rules" in posted[0].settings), JSON.stringify(fields));
  }
});

test("a settings save returns to the current tab, and only to a known one", async () => {
  sites = [{ slug: "acme", settings: {} }];
  const save = (tab: string) => landing(actions.updateSiteSettingsAction(form({ slug: "acme", tab })));
  assert.match(await save("ai"), /^\/sites\/acme\/settings\?tab=ai&ok=/);
  assert.match(await save("https://evil.test"), /^\/sites\/acme\/settings\?ok=/);
  sites = [];
  assert.match(await save("seo"), /^\/sites\/acme\/settings\?tab=seo&err=/);
});

test("the AI test needs the owner role, and sends the typed key only when there is one", async () => {
  role = "editor";
  const refused = await actions.testSiteAiAction("acme", "key");
  assert.equal(refused.ok, false);
  assert.match(refused.message, /owner role/);
  assert.equal(aiCalls.length, 0);

  role = "owner";
  assert.equal((await actions.testSiteAiAction("acme", "  typed  ")).tested, "typed");
  assert.equal((await actions.testSiteAiAction("acme", "")).tested, "saved");
  assert.deepEqual(aiCalls, [{ gemini_api_key: "typed" }, {}]);
});

test("a headless WordPress site keeps both addresses: visitors' for links, WordPress's for sending", async () => {
  await landing(actions.createSiteAction({}, form({
    slug: "headless", base_url: "cms.acme.test", site_type: "wordpress", split_address: "1", visitor_url: "acme.test",
  })));
  assert.equal((posted[0] as unknown as { base_url: string }).base_url, "https://acme.test");
  assert.deepEqual(posted[0].settings.wp, { base_url: "https://cms.acme.test" });
  const without = await actions.createSiteAction({}, form({ slug: "h2", base_url: "cms.acme.test", split_address: "1" }));
  assert.match(without.err ?? "", /visitors use/);
});

test("an assistant key is returned to the form once and never put in an address", async () => {
  engineCalls.length = 0;
  const create = (fields: Record<string, string>) => actions.createAssistantKeyAction({}, form(fields));
  assert.deepEqual(await create({ label: " Claude ", site_slug: "" }), { key: "cfta_once" });
  assert.deepEqual(engineCalls[0], { path: "/assistant-keys", method: "POST", json: { label: "Claude", site_slug: "" } });
  assert.match((await create({ label: "x", site_slug: "gone" })).err ?? "", /not found/);
  assert.match((await create({ label: "x", site_slug: "../sites" })).err ?? "", /Choose a site/);
  assert.equal(engineCalls.length, 2, "a strange site is not sent on");

  const revoke = (id: string) => landing(actions.revokeAssistantKeyAction(form({ key_id: id })));
  assert.match(await revoke("4"), /^\/engine\?ok=/);
  assert.equal(engineCalls.at(-1)!.path, "/assistant-keys/4");
  assert.match(await revoke("4/../../sites/mine"), /^\/engine\?err=/);
  assert.equal(engineCalls.length, 3);
});
