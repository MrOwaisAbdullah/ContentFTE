import { test } from "node:test";
import assert from "node:assert/strict";
import { REVIEW_STATUSES, reviewWaitingCount, sortReviewQueue } from "../lib/review-queue.ts";
import { matchNavHref } from "../lib/nav-active.ts";
import { chooseHomeNextStep, type HomeNextStepInput } from "../lib/home-next-step.ts";

/* ── review queue: drafted drafts must reach review ───────────────────── */

test("review statuses include drafted, generated and needs_review, not generating", () => {
  assert.deepEqual([...REVIEW_STATUSES].sort(), ["drafted", "generated", "needs_review"]);
});

test("reviewWaitingCount counts drafted once and ignores generating", () => {
  const n = reviewWaitingCount({ drafted: 2, generated: 1, needs_review: 3, generating: 5, published: 9 });
  assert.equal(n, 6);
});

test("sortReviewQueue keeps drafted articles and ranks them with generated", () => {
  const queue = sortReviewQueue([
    { id: 1, status: "published", created_at: "2026-12-01" },
    { id: 2, status: "drafted", created_at: "2026-12-03" },
    { id: 3, status: "generating", created_at: "2026-12-02" },
    { id: 4, status: "generated", created_at: "2026-12-01" },
    { id: 5, status: "needs_review", created_at: "2026-12-05" },
  ]);
  assert.deepEqual(queue.map((a) => a.id), [5, 4, 2]);
});

/* ── nav active state ─────────────────────────────────────────────────── */

const NAV = ["/", "/articles/new", "/articles", "/articles/keywords", "/approvals", "/publish", "/engine"];

test("active nav: /articles/new highlights New article, not Articles", () => {
  assert.equal(matchNavHref("/articles/new", NAV), "/articles/new");
});

test("active nav: /articles/123 highlights Articles", () => {
  assert.equal(matchNavHref("/articles/123", NAV), "/articles");
});

test("active nav: keywords page highlights Keywords, not Articles", () => {
  assert.equal(matchNavHref("/articles/keywords", NAV), "/articles/keywords");
});

test("active nav: home only matches the exact home path", () => {
  assert.equal(matchNavHref("/", NAV), "/");
  assert.equal(matchNavHref("/approvals", NAV), "/approvals");
  assert.equal(matchNavHref("/engine/x", NAV), "/engine");
});

test("active nav: users pages map to /users", () => {
  assert.equal(matchNavHref("/users/7", NAV), "/users");
});

/* ── home next step ───────────────────────────────────────────────────── */

function input(overrides: Partial<HomeNextStepInput> = {}): HomeNextStepInput {
  return {
    site: "",
    engineError: false,
    siteMissing: false,
    totalSites: 2,
    criticalFailure: false,
    failedList: "",
    reviewWaiting: 0,
    unfinishedSite: null,
    publishReady: 0,
    generating: 0,
    briefsWaiting: 0,
    briefedArticles: 0,
    briefable: 0,
    keywordsToApprove: 0,
    retryHref: "/?r=1",
    scope: (href) => href,
    ...overrides,
  };
}

test("engine error comes before everything else", () => {
  const step = chooseHomeNextStep(input({ engineError: true, reviewWaiting: 4 }));
  assert.equal(step.tone, "error");
  assert.equal(step.cta.label, "Retry");
});

test("no sites asks for the first site", () => {
  const step = chooseHomeNextStep(input({ totalSites: 0 }));
  assert.equal(step.cta.href, "/sites/new");
});

test("drafts waiting for review come before unfinished setup", () => {
  const step = chooseHomeNextStep(
    input({ reviewWaiting: 2, unfinishedSite: { slug: "acme", name: "Acme" } }),
  );
  assert.equal(step.stepNum, 3);
  assert.equal(step.cta.href, "/approvals");
  assert.equal(step.title, "2 drafts are waiting for review");
});

test("unfinished setup comes before keywords and links to the site", () => {
  const step = chooseHomeNextStep(
    input({ unfinishedSite: { slug: "acme-co", name: "Acme" }, briefable: 5, keywordsToApprove: 9 }),
  );
  assert.equal(step.title, "Finish setting up Acme");
  assert.equal(step.cta.href, "/sites/acme-co/setup");
});

test("approved articles to publish come before keywords", () => {
  const step = chooseHomeNextStep(input({ publishReady: 1, briefable: 3 }));
  assert.equal(step.stepNum, 4);
  assert.equal(step.cta.href, "/publish");
});

test("briefed articles waiting link to the briefed filter", () => {
  const step = chooseHomeNextStep(input({ briefsWaiting: 3, briefedArticles: 2 }));
  assert.equal(step.cta.href, "/articles?status=briefed");
  assert.equal(step.title, "3 briefs are waiting to be written");
});

test("ledger-only briefs link to the briefs page", () => {
  const step = chooseHomeNextStep(input({ briefsWaiting: 1, briefedArticles: 0 }));
  assert.equal(step.cta.href, "/articles/briefs");
});

test("nothing to do asks to write a new article", () => {
  const step = chooseHomeNextStep(input());
  assert.equal(step.title, "Write a new article");
  assert.equal(step.cta.href, "/articles/new");
});

test("only keywords nobody has approved ask for a choice", () => {
  assert.equal(chooseHomeNextStep(input({ keywordsToApprove: 1 })).title, "1 keyword is waiting for your choice");
  // The one keyword already has its article: the next step is a new article, not the Keywords page.
  assert.equal(chooseHomeNextStep(input({ keywordsToApprove: 0 })).cta.href, "/articles/new");
});

test("scope is applied to internal links", () => {
  const step = chooseHomeNextStep(
    input({ site: "acme", scope: (href) => `${href}?site=acme`, reviewWaiting: 1 }),
  );
  assert.equal(step.cta.href, "/approvals?site=acme");
});

test("unknown counts do not claim there is work to do", () => {
  const step = chooseHomeNextStep(
    input({ reviewWaiting: null, publishReady: null, generating: null, briefable: null, keywordsToApprove: null }),
  );
  assert.equal(step.title, "Write a new article");
});
