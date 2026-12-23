import { test } from "node:test";
import assert from "node:assert/strict";
import { shownSite, siteInPath, siteToAdd, switchSiteHref, withSite } from "../lib/site-memory.ts";

const q = (s = "") => new URLSearchParams(s);

test("a page without ?site= gets the remembered site", () => {
  for (const path of ["/", "/articles", "/articles/keywords", "/articles/new", "/approvals", "/publish", "/insights", "/logs"]) {
    assert.equal(siteToAdd(path, q(), "acme"), "acme", path);
  }
  assert.equal(siteToAdd("/articles", q("status=drafted"), "acme"), "acme");
});

test("an address that names a site, or asks for all of them, is left alone", () => {
  assert.equal(siteToAdd("/articles", q("site=other"), "acme"), "");
  assert.equal(siteToAdd("/articles", q("site="), "acme"), "");
  assert.equal(siteToAdd("/articles", q(), undefined), "");
  assert.equal(siteToAdd("/articles", q(), "a/../b?x=1"), "", "a tampered cookie is ignored");
});

test("detail and setup pages are never redirected", () => {
  for (const path of ["/articles/12", "/sites", "/sites/acme", "/engine", "/users"]) {
    assert.equal(siteToAdd(path, q(), "acme"), "", path);
  }
});

test("the top bar keeps showing the site on pages without a filter", () => {
  assert.equal(shownSite("/articles/12", q("tab=images"), "acme"), "acme");
  assert.equal(shownSite("/articles", q("site="), "acme"), "");
  assert.equal(shownSite("/sites/other/settings", q(), "acme"), "other");
  assert.equal(siteInPath("/sites/new"), "");
});

test("switching site keeps the page but not the page number", () => {
  assert.equal(switchSiteHref("/logs", q("kind=cost&offset=200&site=a"), "b"), "/logs?kind=cost&site=b");
  assert.equal(switchSiteHref("/approvals", q("site=a"), ""), "/approvals?site=");
});

test("switching site on one article or one site goes somewhere that belongs to the new site", () => {
  assert.equal(switchSiteHref("/articles/12", q("tab=images"), "b"), "/articles?site=b");
  assert.equal(switchSiteHref("/sites/a/settings", q("tab=images"), "b"), "/sites/b/settings?tab=images");
  assert.equal(switchSiteHref("/sites/a", q(), ""), "/sites");
});

test("sidebar links carry the site only where it is used", () => {
  assert.equal(withSite("/publish", "acme"), "/publish?site=acme");
  assert.equal(withSite("/engine", "acme"), "/engine");
  assert.equal(withSite("/publish", ""), "/publish");
});
