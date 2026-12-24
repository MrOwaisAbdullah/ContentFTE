// The Setup checklist's view model and the settings tab choice.
import { test } from "node:test";
import assert from "node:assert/strict";
import { setupSummary, setupView } from "../app/(console)/sites/[slug]/setup-steps.ts";
import { NO_ANSWERS, briefFromAnswers } from "../lib/brief-text.ts";
import { siteAddress, siteIdFrom } from "../lib/site-id.ts";
import { defaultTab, parseTab } from "../app/(console)/sites/[slug]/settings-tabs.ts";

function setup(done: string, site_type = "wordpress") {
  const keys = ["connect", "ai", "search", "voice", "images", "automation", "first_article"] as const;
  return {
    site: "acme",
    site_type,
    steps: keys.map((key) => ({
      key,
      required: !["search", "voice", "images", "automation"].includes(key),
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
  assert.deepEqual(next("connect ai first_article"), ["search"]);
  assert.deepEqual(next("connect ai search voice images automation first_article"), []);
});

test("progress, completion, titles and links", () => {
  const view = setupView(setup("connect voice"), "acme");
  assert.equal(view.done, 2);
  assert.equal(view.total, 7);
  assert.equal(view.complete, false);
  assert.equal(view.items[1].title, "Add an AI key");
  assert.equal(view.items[1].href, "/sites/acme/setup?step=ai", "unfinished: the guided setup");
  assert.equal(view.items[0].href, "/sites/acme/settings?tab=wordpress", "finished: its setting");
  assert.equal(view.items[6].href, "/articles/new?site=acme");
  assert.equal(view.items[2].href, "/sites/acme/setup?step=search", "unfinished: the guided setup");
  assert.equal(setupView(setup("search"), "acme").items[2].href, "/engine", "connected: the shared keys page");
  assert.equal(setupView(setup("", "custom"), "acme").items[0].title, "Connect your website");
  assert.equal(setupView(setup("connect", "custom"), "acme").items[0].href, "/sites/acme/settings?tab=wordpress");
});

test("the list summary is finished once every required step is done", () => {
  assert.deepEqual(setupSummary(setup("connect ai first_article"), "acme"), { finished: true, text: "Finished" });
  assert.deepEqual(setupSummary(setup("connect"), "acme"), { finished: false, text: "Next: Add an AI key" });
});

test("tabs are allow-listed and default to the unfinished WordPress connection", () => {
  assert.equal(parseTab("keys"), "keys");
  assert.equal(parseTab("nope"), undefined);
  assert.equal(parseTab(undefined), undefined);
  assert.equal(defaultTab("wordpress", false), "wordpress");
  assert.equal(defaultTab("wordpress", true), "cadence");
  assert.equal(defaultTab("custom", false), "cadence");
});

test("a new site gets its ID and address from what was typed", () => {
  assert.equal(siteIdFrom("Lion Up  Digital!", ""), "lion-up-digital");
  assert.equal(siteIdFrom("Café Été", ""), "cafe-ete");
  assert.equal(siteIdFrom("دکان", "https://www.shop.pk/en"), "shop-pk");
  assert.equal(siteAddress(" mysite.com/ "), "https://mysite.com");
  assert.equal(siteAddress("localhost:8080"), "https://localhost:8080");
  assert.equal(siteAddress("http://a.test/blog/"), "http://a.test/blog");
  assert.equal(siteAddress("javascript:alert(1)"), "javascript:alert(1)", "left for the address check to refuse");
});

test("guided answers become a labelled brief, one line per label", () => {
  const brief = briefFromAnswers({ ...NO_ANSWERS, topic: "Office cleaning", keyword: "office deep cleaning", cover: "how often\nGoal: costs.\n\n" });
  assert.equal(brief, "Topic: Office cleaning\nMain keyword: office deep cleaning\nCover: how often; Goal: costs");
  assert.equal(briefFromAnswers(NO_ANSWERS), "");
});
