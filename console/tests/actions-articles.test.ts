// Server-action tests (CON-15): the real actions/articles.ts, with the engine client, the session guard,
// next/cache and the flash redirect mocked. Covers the contract every action must keep: the guard runs first,
// ids are validated before the engine is called, engine errors land back on a safe page, the quality-gate
// refusal (409) goes to the article page, and return targets are allow-listed (never an open redirect).
import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

class Redirect extends Error {
  url: string;
  constructor(url: string) {
    super(`redirect ${url}`);
    this.url = url;
  }
}
class EngineError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const calls: { guard: number; need: string[]; engine: Array<[string, unknown]>; revalidated: string[] } = {
  guard: 0,
  need: [],
  engine: [],
  revalidated: [],
};
let engineImpl: (path: string, init?: unknown) => unknown = () => ({});

mock.module("next/cache", { namedExports: { revalidatePath: (p: string) => calls.revalidated.push(p) } });
mock.module("@/lib/flash-redirect", {
  namedExports: {
    redirect: (url: string) => {
      throw new Redirect(url);
    },
  },
});
mock.module("@/lib/guard", {
  namedExports: {
    requireOperator: async (_f: FormData, _r?: string, need = "owner") => {
      calls.guard += 1;
      calls.need.push(need);
    },
  },
});
mock.module("@/lib/engine", {
  namedExports: {
    EngineError,
    clearEngineCache: () => {},
    engine: async (path: string, init?: unknown) => {
      calls.engine.push([path, init]);
      return engineImpl(path, init);
    },
  },
});

const actions = await import("../actions/articles.ts");
const stages = await import("../actions/stages.ts");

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
  assert.fail("the action did not redirect");
}

beforeEach(() => {
  calls.guard = 0;
  calls.need = [];
  calls.engine = [];
  calls.revalidated = [];
  engineImpl = () => ({});
});

test("an invalid id never reaches the engine", async () => {
  const url = await landing(actions.generateArticleAction(form({ id: "NaN" })));
  assert.equal(url, "/articles?err=invalid%20id");
  assert.equal(calls.guard, 1);
  assert.equal(calls.engine.length, 0);
});

test("create requires a keyword and a site, and lands on the new article", async () => {
  assert.match(await landing(actions.createArticleAction(form({ site: "s" }))), /keyword%20is%20required/);
  engineImpl = () => ({ id: 42, status: "briefed" });
  const url = await landing(actions.createArticleAction(form({ keyword: "best crm", site: "acme" })));
  assert.match(url, /^\/articles\/42\?ok=/);
  const [path, init] = calls.engine[0] as [string, { json: Record<string, unknown> }];
  assert.equal(path, "/articles");
  assert.equal(init.json.site_slug, "acme");
  assert.equal(init.json.keyword, "best crm");
});

test("a quality-gate refusal (409) goes to the article page, not back to the queue", async () => {
  engineImpl = () => {
    throw new EngineError(409, "409 quality gate failed: eval gate: overall 70 < 90");
  };
  const url = await landing(actions.approveArticleAction(form({ id: "7", approved: "1", from: "/publish" })));
  assert.equal(url.split("?")[0], "/articles/7");
  assert.match(decodeURIComponent(url), /quality gate failed/);
});

test("approve returns to an allow-listed queue, never to an arbitrary URL", async () => {
  const ok = await landing(actions.approveArticleAction(form({ id: "7", approved: "1", from: "https://evil.example" })));
  assert.match(ok, /^\/articles\/7\?ok=/);
  assert.deepEqual((calls.engine[0][1] as { json: unknown }).json, { approved: true, note: "", force: false });
});

test("force is only sent together with an approval", async () => {
  await landing(actions.approveArticleAction(form({ id: "3", approved: "0", force: "1" })));
  assert.equal((calls.engine[0][1] as { json: { force: boolean } }).json.force, false);
});

test("an engine error on publish comes back as ?err on the article", async () => {
  engineImpl = () => {
    throw new EngineError(502, "502 wordpress unreachable");
  };
  const url = await landing(actions.publishArticleAction(form({ id: "5", mode: "draft" })));
  assert.equal(url.split("?")[0], "/articles/5");
  assert.match(decodeURIComponent(url), /wordpress unreachable/);
});

test("regenerate needs an image name and reports a skipped slot as an error", async () => {
  assert.match(await landing(actions.regenerateImageAction(form({ id: "9" }))), /image%20name%20missing/);
  engineImpl = () => ({ skipped: "budget exceeded" });
  const url = await landing(actions.regenerateImageAction(form({ id: "9", name: "hero.png" })));
  assert.match(decodeURIComponent(url), /image not regenerated — budget exceeded/);
  assert.equal(calls.engine.at(-1)?.[0], "/articles/9/images/hero.png/regenerate");
});

test("a stage run is scoped to the chosen site and reports a 409 back on /stages", async () => {
  const ok = await landing(stages.runStageAction(form({ stage: "serp_drift", site: "acme" })));
  assert.equal(ok, "/stages?started=serp_drift");
  assert.deepEqual(calls.engine[0], ["/run/serp_drift", { method: "POST", json: { site_slug: "acme" } }]);
  engineImpl = () => {
    throw new EngineError(409, "409 stage already running");
  };
  assert.match(await landing(stages.runStageAction(form({ stage: "decay" }))), /^\/stages\?err=409/);
  assert.deepEqual((calls.engine.at(-1)?.[1] as { json: unknown }).json, {});
});

test("reviewers work the content; publishing, refresh, delete and stage runs stay with the owner", async () => {
  await landing(actions.approveArticleAction(form({ id: "1", approved: "1" })));
  await landing(actions.generateArticleAction(form({ id: "1" })));
  await landing(actions.publishArticleAction(form({ id: "1" })));
  await landing(actions.refreshArticleAction(form({ id: "1" })));
  await landing(actions.deleteArticleAction(form({ id: "1" })));
  await landing(stages.runStageAction(form({ stage: "decay" })));
  assert.deepEqual(calls.need, ["reviewer", "reviewer", "owner", "owner", "owner", "owner"]);
});
