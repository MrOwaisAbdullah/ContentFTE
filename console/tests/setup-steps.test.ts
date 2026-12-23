// The Setup checklist's view model and the settings tab choice.
import { test } from "node:test";
import assert from "node:assert/strict";
import { setupSummary, setupView } from "../app/(console)/sites/[slug]/setup-steps.ts";
import { defaultTab, parseTab } from "../app/(console)/sites/[slug]/settings-tabs.ts";

function setup(done: string, site_type = "wordpress") {
  const keys = ["connect", "ai", "voice", "automation", "first_article"] as const;
  return {
    site: "acme",
    site_type,
    steps: keys.map((key) => ({
      key,
      required: key !== "voice" && key !== "automation",
      done: done.split(" ").includes(key),
    })),
    ai: { gemini: "" as const, openrouter: false, ready: false },
    person_approves: true,
    ready: false,
  };
}

const next = (done: string) => setupView(setup(done), "acme").items.filter((i) => i.state === "next").map((i) => i.key);

test("exactly one step is next: required ones first, then optional ones", () => {
  assert.deepEqual(next(""), ["connect"]);
  assert.deepEqual(next("connect"), ["ai"]);
  assert.deepEqual(next("connect ai"), ["first_article"]);
  assert.deepEqual(next("connect ai first_article"), ["voice"]);
  assert.deepEqual(next("connect ai voice automation first_article"), []);
});

test("progress, completion, titles and links", () => {
  const view = setupView(setup("connect voice"), "acme");
  assert.equal(view.done, 2);
  assert.equal(view.total, 5);
  assert.equal(view.complete, false);
  assert.equal(view.items[1].title, "AI key");
  assert.equal(view.items[1].href, "/sites/acme/settings?tab=ai");
  assert.equal(view.items[4].href, "/articles/new?site=acme");
  assert.equal(setupView(setup("", "custom"), "acme").items[0].title, "Add the site address");
});

test("the list summary is finished once every required step is done", () => {
  assert.deepEqual(setupSummary(setup("connect ai first_article"), "acme"), { finished: true, text: "Finished" });
  assert.deepEqual(setupSummary(setup("connect"), "acme"), { finished: false, text: "Next: AI key" });
});

test("tabs are allow-listed and default to the unfinished WordPress connection", () => {
  assert.equal(parseTab("keys"), "keys");
  assert.equal(parseTab("nope"), undefined);
  assert.equal(parseTab(undefined), undefined);
  assert.equal(defaultTab("wordpress", false), "wordpress");
  assert.equal(defaultTab("wordpress", true), "cadence");
  assert.equal(defaultTab("custom", false), "cadence");
});
