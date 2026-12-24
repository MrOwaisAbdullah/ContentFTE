// Help for outside services, the unfinished-setup reminder, and where to go after an article.
import { test, mock } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { RECEIVER_SAMPLE, wpAuthorizeUrl } from "../lib/guides.ts";
import { reminderFor } from "../lib/setup-reminder.ts";
import { upNext } from "../app/(console)/articles/[id]/flow.ts";

test("the WordPress link opens the site's own password page, for web addresses only", () => {
  const page = "/wp-admin/authorize-application.php?app_name=ContentFTE";
  assert.equal(wpAuthorizeUrl("https://shop.test"), `https://shop.test${page}`);
  assert.equal(wpAuthorizeUrl(" https://shop.test/blog/ "), `https://shop.test/blog${page}`);
  assert.equal(wpAuthorizeUrl("https://shop.test/wp-admin/"), `https://shop.test${page}`);
  for (const bad of ["", "shop.test", "javascript:alert(1)"]) assert.equal(wpAuthorizeUrl(bad), "");
});

test("the code given to developers accepts a real delivery and refuses anything else", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "cfte-sample-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  writeFileSync(join(dir, "route.ts"), RECEIVER_SAMPLE);
  const { POST } = await import(pathToFileURL(join(dir, "route.ts")).href);

  // Signed by the engine itself: lib/custom_site.py sign("s3cret", body, 1766500000).
  const body = '{"article_id":7,"event":"article.published","title":"Café"}';
  const signature = "t=1766500000,v1=5dc215d70530a5fe595185da1a88493087bf6c5da67c6ac571a401fd66e8ac4e";
  mock.timers.enable({ apis: ["Date"], now: 1766500000_000 });
  t.after(() => mock.timers.reset());
  process.env.CONTENTFTE_SECRET = "s3cret";
  t.after(() => delete process.env.CONTENTFTE_SECRET);
  const status = async (text: string, header?: string) =>
    (await POST(new Request("https://a.test", { method: "POST", body: text, headers: header ? { "x-cfte-signature": header } : {} }))).status;

  assert.equal(await status(body, signature), 200);
  assert.equal(await status(body.replace("7", "8"), signature), 401, "changed on the way");
  assert.equal(await status(body), 401, "not signed");
  assert.equal(await status(body, "t=1766500000,v1=zz"), 401);
  mock.timers.setTime(1766500000_000 + 600_000);
  assert.equal(await status(body, signature), 401, "an old message sent again");
});

const site = (slug: string) => ({ slug, name: slug, done: 1, total: 6, next: "Add an AI key", href: `/sites/${slug}/setup?step=ai` });

test("the setup reminder follows the shown site and stays off pages that show the setup", () => {
  const list = [site("a"), site("b")];
  assert.equal(reminderFor("/articles", "b", list)?.slug, "b");
  assert.equal(reminderFor("/articles", "", list)?.slug, "a", "all sites: the first unfinished one");
  assert.equal(reminderFor("/articles", "finished", list), null, "the shown site is ready");
  assert.equal(reminderFor("/sites/b/settings", "b", list)?.slug, "b");
  for (const quiet of ["/", "/sites", "/sites/new", "/sites/b", "/sites/b/setup", "/articles/12"]) {
    assert.equal(reminderFor(quiet, "b", list), null, quiet);
  }
});

const article = (id: number, status: string, site_slug = "a") => ({ id, title: `T${id}`, slug: `t${id}`, status, site_slug, created_at: `2026-01-0${id}` });

test("after an article: the next draft of the same site, then posts to publish, never another site's", () => {
  const here = { id: 1, site: "a" };
  const next = upNext([article(1, "drafted"), article(2, "drafted", "b"), article(3, "generated"), article(4, "approved")], here);
  assert.deepEqual(next, { href: "/articles/3", label: "Next draft to read", title: "T3", more: 0 });
  assert.equal(upNext([article(1, "drafted"), article(2, "drafted", "b")], here), null, "another brand's draft is not next");
  assert.equal(upNext([article(2, "drafted", "")], { id: 1, site: "" }), null, "the site could not be read");
  assert.equal(upNext([article(1, "drafted"), article(4, "approved")], here)?.label, "Next post to publish");
  assert.equal(upNext([article(1, "drafted"), article(5, "published"), article(6, "generating")], here), null);
});
