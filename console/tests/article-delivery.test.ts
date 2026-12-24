import { test } from "node:test";
import assert from "node:assert/strict";
import { shownStatus } from "../lib/article-delivery";
import { statusLabel } from "../lib/status-label";
import { nameOf, siteNames } from "../lib/site-names";

test("a published article that is not on the site is not called Published", () => {
  assert.equal(statusLabel(shownStatus({ status: "published", delivery: "failed" })), "Not sent");
  assert.equal(statusLabel(shownStatus({ status: "published", delivery: "draft" })), "Draft in WordPress");
  assert.equal(shownStatus({ status: "published", delivery: "live" }), "published");
  assert.equal(shownStatus({ status: "published" }), "published", "an older engine sends no delivery");
  assert.equal(shownStatus({ status: "approved", delivery: "" }), "approved");
});

test("sites are called by their name, and by their ID only when the name is unknown", () => {
  const names = siteNames([{ slug: "a", name: " My blog " }, { slug: "b", name: "" }]);
  assert.equal(nameOf(names, "a"), "My blog");
  assert.equal(nameOf(names, "b"), "b");
  assert.equal(nameOf(names, "gone"), "gone");
});

test("the Publish step is still to do while the post waits as a WordPress draft", async () => {
  const { articleFlow } = await import("../app/(console)/articles/[id]/flow.ts");
  const last = (wpDraft: boolean) =>
    articleFlow({ status: "published", hasContent: true, wpDraft, run: null }).steps.at(-1)?.state;
  assert.equal(last(true), "current");
  assert.equal(last(false), "done");
});
