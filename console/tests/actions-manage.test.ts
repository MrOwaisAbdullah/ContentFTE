// actions/manage.ts: the role and the engine are checked before anything is sent, and answers come back per item.
import { test, mock, beforeEach } from "node:test";
import assert from "node:assert/strict";

class EngineError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}
let sent: Array<[string, { method: string; json: Record<string, unknown> }]> = [];
let pages: string[] = [];
let role = "owner";
let impl: () => unknown = () => ({ done: 1, failed: 0, results: [{ id: 1, label: "Bins", ok: true }] });

mock.module("next/cache", { namedExports: { revalidatePath: (p: string) => pages.push(p) } });
mock.module("@/lib/engine", {
  namedExports: {
    EngineError,
    clearEngineCache: () => {},
    engine: async (path: string, init: (typeof sent)[number][1]) => {
      sent.push([path, init]);
      return impl();
    },
  },
});
mock.module("@/lib/session", { namedExports: { currentUser: async () => (role ? { name: "sam", role } : null) } });
mock.module("@/lib/instances", { namedExports: { currentInstance: async () => ({ name: "main" }) } });

const m = await import("../actions/manage.ts");

beforeEach(() => {
  sent = [];
  pages = [];
  role = "owner";
  impl = () => ({ done: 1, failed: 0, results: [{ id: 1, label: "Bins", ok: true }] });
});

test("a decision goes out once, with clean ids and the reason", async () => {
  const out = await m.decideArticlesAction("main", [1, 1, -4], "reject", "  not for us  ", true);
  assert.equal(out.done, 1);
  assert.deepEqual(sent[0], ["/articles/decide", { method: "POST", json: { ids: [1], decision: "reject", reason: "not for us", keep_topic: true } }]);
  assert.ok(pages.includes("/approvals") && pages.includes("/articles"));
});

test("reviewers decide, only the owner deletes, clients do neither", async () => {
  role = "reviewer";
  assert.equal((await m.decideArticlesAction("main", [1], "approve")).done, 1);
  assert.match((await m.deleteArticlesAction("main", [1])).error ?? "", /owner role/);
  assert.match((await m.deleteTopicsAction("main", "acme", [1])).error ?? "", /owner role/);
  role = "client";
  assert.match((await m.decideTopicsAction("main", "acme", [1], "approve")).error ?? "", /reviewer role/);
  assert.equal((await m.editTopicAction("main", 1, { keyword: "bins", intent: "", reason: "" })).ok, false);
  role = "";
  assert.match((await m.addTopicsAction("main", "acme", "bins")).error ?? "", /signed out/);
  assert.equal(sent.length, 1);
});

test("a page of another engine can't decide about this one's articles", async () => {
  const out = await m.deleteArticlesAction("second", [1]);
  assert.match(out.error ?? "", /switched in another tab/);
  assert.equal(sent.length, 0);
});

test("a pasted list becomes topics without its bullets and numbers", async () => {
  await m.addTopicsAction("main", "acme", "- kitchen bins\r\n2) hotel bins\n\n3 litre bins\n• steel lids", false);
  assert.deepEqual(sent[0][1].json.topics, ["kitchen bins", "hotel bins", "3 litre bins", "steel lids"]);
  assert.equal(sent[0][0], "/sites/acme/topics");
  assert.match((await m.addTopicsAction("main", "../x", "bins")).error ?? "", /choose a site/);
});

test("an engine refusal comes back in words, without its status number", async () => {
  impl = () => {
    throw new EngineError(400, "400 say why");
  };
  assert.equal((await m.decideTopicsAction("main", "acme", [1], "reject", "")).error, "say why");
});
