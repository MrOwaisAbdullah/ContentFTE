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

let role = "reviewer";
mock.module("@/lib/session", {
  namedExports: { currentUser: async () => (role ? { name: "sam", role } : null) },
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
  role = "reviewer";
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
  assert.match(decodeURIComponent(url), /Check before you approve/);
  assert.doesNotMatch(decodeURIComponent(url), /eval gate/);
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

test("a post that WordPress refuses is reported as a failure, on the article", async () => {
  engineImpl = () => ({ status: "published", wp: { ok: false, error: "WordPress not configured" } });
  const url = await landing(actions.publishArticleAction(form({ id: "5", mode: "publish", from: "/publish" })));
  assert.match(decodeURIComponent(url), /^\/articles\/5\?err=The article did not reach your site: WordPress not configured/);
});

test("a website that does not accept the post is reported, and says when it is sent again", async () => {
  engineImpl = () => ({ status: "published", delivery: { status: "error", message: "HTTP 404", queued: true } });
  const url = decodeURIComponent(await landing(actions.publishArticleAction(form({ id: "5", mode: "publish" }))));
  assert.match(url, /^\/articles\/5\?err=.*did not accept it \(HTTP 404\)\. It is sent again automatically\./);
  engineImpl = () => ({ status: "published", delivery: { status: "ok" } });
  assert.match(await landing(actions.publishArticleAction(form({ id: "5", mode: "publish" }))), /\?ok=/);
});

test("regenerate needs an image name and reports a skipped slot as an error", async () => {
  assert.match(await landing(actions.regenerateImageAction(form({ id: "9" }))), /tab=media&err=image\+name\+missing/);
  engineImpl = () => ({ skipped: "budget exceeded" });
  const url = await landing(actions.regenerateImageAction(form({ id: "9", name: "hero.png" })));
  assert.equal(new URL(url, "http://x").searchParams.get("err"), "The picture was not made again: budget exceeded");
  assert.equal(calls.engine.at(-1)?.[0], "/articles/9/images/hero.png/regenerate");
});

test("making pictures stays on the Images tab and never claims pictures that were not made", async () => {
  const say = async (answer: unknown) => {
    engineImpl = () => answer;
    const url = new URL(await landing(actions.stageImagesAction(form({ id: "9" }))), "http://x");
    assert.equal(url.pathname, "/articles/9");
    assert.equal(url.searchParams.get("tab"), "media");
    return { ok: url.searchParams.get("ok"), err: url.searchParams.get("err") };
  };
  assert.deepEqual(await say({ images: 3, featured: true, inpost: 2, errors: [] }), { ok: "3 pictures are ready.", err: null });
  const none = await say({ images: 0, skipped: "no image provider credentials (CLOUDFLARE_API_TOKEN / PEXELS_API_KEY)" });
  assert.equal(none.ok, null);
  assert.match(none.err ?? "", /^No pictures were made: no picture service is connected/);
  const failed = await say({ images: 0, featured: false, inpost: 0, errors: ["featured: quota used up"] });
  assert.equal(failed.err, "No pictures were made: Featured picture: quota used up.");
  assert.match((await say({ images: 2, skipped: "images already staged" })).ok ?? "", /already has its pictures/);
  assert.match((await say({ images: 1, featured: true, inpost: 0, errors: ["inpost[Costs]: timeout"] })).ok ?? "", /1 picture is ready\. Not made: Picture for "Costs": timeout/);
});

test("a stage run is scoped to the chosen site and reports a 409 back", async () => {
  const ok = await landing(stages.runStageAction(form({ stage: "serp_drift", site: "acme" })));
  assert.match(ok, /^\/logs\?site=acme&kind=stage&ok=/);
  assert.match(await landing(stages.runStageAction(form({ stage: "brief", site: "acme", from: "briefs" }))), /^\/articles\/briefs\?site=acme&ok=/);
  assert.match(await landing(stages.runStageAction(form({ stage: "brief", from: "//evil.test" }))), /^\/logs\?/);
  assert.deepEqual(calls.engine[0], ["/run/serp_drift", { method: "POST", json: { site_slug: "acme" } }]);
  engineImpl = () => {
    throw new EngineError(409, "409 stage already running");
  };
  assert.match(await landing(stages.runStageAction(form({ stage: "decay" }))), /^\/logs\?kind=stage&err=409/);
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

type Sent = [string, { method?: string; json: Record<string, unknown> }];

test("a pasted brief needs no keyword and is sent with line ends normalised", async () => {
  engineImpl = () => ({ id: 8, status: "briefed", instant_triggered: true });
  const url = await landing(
    actions.newArticleAction(
      { error: "", attempt: 0 },
      form({ site: "acme", brief: "Topic: Cleaning\r\nReader: managers", owner_evidence: "12 sites", instant: "1" }),
    ),
  );
  assert.match(decodeURIComponent(url), /^\/articles\/8\?ok=.*Writing has started/);
  const [, init] = calls.engine[0] as Sent;
  assert.deepEqual(init.json, {
    site_slug: "acme",
    brief: { operator_brief: "Topic: Cleaning\nReader: managers", owner_evidence: "12 sites" },
    instant: true,
  });
});

test("a failed save returns the error as state instead of redirecting", async () => {
  engineImpl = () => {
    throw new EngineError(400, "no keyword found");
  };
  const state = await actions.newArticleAction({ error: "", attempt: 0 }, form({ site: "acme", brief: "hello" }));
  assert.deepEqual(state, { error: "no keyword found", attempt: 1 });
  const empty = await actions.newArticleAction(state, form({ site: "acme" }));
  assert.match(empty.error, /keyword is required/);
  assert.equal(calls.engine.length, 1);
});

test("a writing run that was refused is never reported as started", async () => {
  engineImpl = () => ({ id: 3, instant_triggered: false, instant_error: { error: "No AI key", code: "ai_not_configured" } });
  const quiet = await landing(actions.createArticleAction(form({ site: "acme", keyword: "k", instant: "1" })));
  assert.doesNotMatch(decodeURIComponent(quiet), /started|err=/);
  engineImpl = () => ({ id: 3, instant_triggered: false, instant_error: { error: "already has a draft", code: "invalid_state" } });
  const loud = await landing(actions.createArticleAction(form({ site: "acme", keyword: "k", instant: "1" })));
  assert.match(decodeURIComponent(loud), /\?err=.*did not start: already has a draft/);
});

test("generate starts a background run, and rewrite asks for regenerate", async () => {
  await landing(actions.generateArticleAction(form({ id: "4" })));
  await landing(actions.generateArticleAction(form({ id: "4", regenerate: "1" })));
  const sent = calls.engine as Sent[];
  assert.deepEqual(sent.map(([p, i]) => [p, i.json]), [
    ["/articles/4/run", { regenerate: false }],
    ["/articles/4/run", { regenerate: true }],
  ]);
});

test("a refusal already saved on the article is not repeated as an alert", async () => {
  engineImpl = (_path, init) => {
    if ((init as { method?: string } | undefined)?.method === "POST") throw new EngineError(400, "No AI key. Add one.");
    return { id: 4, status: "briefed", run: { state: "failed", error: "No AI key" } };
  };
  assert.equal(await landing(actions.generateArticleAction(form({ id: "4" }))), "/articles/4");
  engineImpl = (_path, init) => {
    if ((init as { method?: string } | undefined)?.method === "POST") throw new EngineError(503, "engine unreachable");
    return { id: 4, status: "briefed", run: null };
  };
  assert.match(await landing(actions.generateArticleAction(form({ id: "4" }))), /err=engine%20unreachable/);
});

test("the brief is replaced with PUT, and an empty brief never reaches the engine", async () => {
  const state = await actions.updateBriefAction({ error: "", attempt: 0 }, form({ id: "6", text: "  " }));
  assert.match(state.error, /empty/);
  assert.equal(calls.engine.length, 0);
  await landing(actions.updateBriefAction(state, form({ id: "6", text: "Topic: x", owner_evidence: "y" })));
  const [path, init] = calls.engine[0] as Sent;
  assert.equal(path, "/articles/6/brief");
  assert.equal(init.method, "PUT");
  assert.deepEqual(init.json, { text: "Topic: x", owner_evidence: "y" });
});

test("data actions check the session and role before calling the engine", async () => {
  role = "client";
  assert.equal((await actions.parseBriefAction("Topic: x")).ok, false);
  assert.equal(await actions.siteStateAction("acme"), null);
  role = "";
  assert.equal(await actions.getArticleRunAction(1), null);
  assert.equal(calls.engine.length, 0);
  role = "reviewer";
  assert.equal(await actions.siteStateAction("../x"), null);
  assert.equal(await actions.getArticleRunAction(Number.NaN), null);
  assert.equal(calls.engine.length, 0);
});

test("sending back or rejecting one article needs a reason, and says when nothing changed", async () => {
  const decide = (fields: Record<string, string>) => landing(actions.decideArticleAction(form({ id: "7", ...fields })));
  assert.match(decodeURIComponent(await decide({ decision: "reject", reason: "no" })), /Say in a few words why/);
  assert.match(decodeURIComponent(await decide({ decision: "publish", reason: "because I can" })), /Unknown decision/);
  assert.equal(calls.engine.length, 0);
  engineImpl = () => ({ done: 1, failed: 0, results: [{ id: 7, label: "Bins", ok: true }] });
  assert.match(decodeURIComponent(await decide({ decision: "send_back", reason: "add our prices" })), /ok=Sent back/);
  assert.deepEqual((calls.engine[0][1] as { json: unknown }).json, { ids: [7], decision: "send_back", reason: "add our prices", keep_topic: false });
  engineImpl = () => ({ done: 0, failed: 1, results: [{ id: 7, label: "Bins", ok: false, problem: "it is published" }] });
  assert.match(decodeURIComponent(await decide({ decision: "reject", reason: "not for us" })), /err=Nothing was changed: it is published/);
});

test("asking for a review calls the judge and says when it could not run", async () => {
  const review = () => landing(actions.reviewArticleAction(form({ id: "7" })));
  engineImpl = () => ({ saved: true });
  assert.match(decodeURIComponent(await review()), /ok=Reviewed/);
  assert.equal(calls.engine[0][0], "/articles/7/judge");
  engineImpl = () => {
    throw new Error("the judge could not run");
  };
  assert.match(decodeURIComponent(await review()), /err=.*could not run/);
});

test("answers and transcripts go to the engine, and an empty form says so", async () => {
  assert.match(decodeURIComponent(await landing(actions.saveAnswersAction(form({ id: "7", question0: "Q?", answer0: "" })))), /at least one answer/);
  assert.equal(calls.engine.length, 0);
  engineImpl = () => ({});
  await landing(actions.saveAnswersAction(form({ id: "7", question0: "Q?", answer0: "I paid 4,500 rupees for it in 2021." })));
  assert.deepEqual((calls.engine[0][1] as { json: unknown }).json, { answers: [{ question: "Q?", answer: "I paid 4,500 rupees for it in 2021." }] });
  await landing(actions.removeSourceAction(form({ id: "7", source: "../../ab12" })));
  assert.equal(calls.engine[1][0], "/articles/7/sources/ab12");
});
