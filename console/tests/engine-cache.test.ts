// Saving something must show on the very next page, also when the action was called from a form in the browser.
import { test, mock } from "node:test";
import assert from "node:assert/strict";

const at = (path: string) => new URL(path, import.meta.url).href;
mock.module(at("../lib/instances.ts"), { namedExports: { currentInstance: async () => ({ name: "default", baseUrl: "http://engine.test", apiKey: "k" }) } });
mock.module(at("../lib/session.ts"), { namedExports: { currentUser: async () => ({ name: "operator", role: "owner" }) } });

test("clearing the page cache in one copy of the module clears it in the other", async (t) => {
  let calls = 0;
  t.mock.method(globalThis, "fetch", async () => Response.json({ sites: [], count: ++calls }));
  // Next builds actions imported by client components as their own copy of this module.
  const page = await import(at("../lib/engine.ts") + "?copy=page");
  const action = await import(at("../lib/engine.ts") + "?copy=action");
  assert.notEqual(page.clearEngineCache, action.clearEngineCache, "two copies, as in a Next build");

  assert.equal((await page.engineCached("/sites")).count, 1);
  assert.equal((await page.engineCached("/sites")).count, 1, "kept for a few seconds");
  action.clearEngineCache();
  assert.equal((await page.engineCached("/sites")).count, 2, "read again after the action saved");
});
