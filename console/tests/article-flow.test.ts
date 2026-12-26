// The article page's step tracker and next action, from article status + background run.
import { test } from "node:test";
import assert from "node:assert/strict";
import { approvalPromise, articleFlow, formatElapsed, isAiKeyProblem, plainFailure, publishChoices, reviewCopy } from "../app/(console)/articles/[id]/flow.ts";

const states = (f: ReturnType<typeof articleFlow>) => f.steps.map((s) => s.state).join(",");

test("a new article waits to be written", () => {
  const f = articleFlow({ status: "briefed", hasContent: false, run: null });
  assert.equal(f.phase, "briefed");
  assert.equal(states(f), "done,current,todo,todo,todo");
});

test("an active run wins over the status and marks the right step", () => {
  assert.equal(articleFlow({ status: "approved", hasContent: true, run: { state: "queued" } }).phase, "running");
  const f = articleFlow({ status: "drafted", hasContent: true, run: { state: "images" } });
  assert.equal(states(f), "done,done,current,todo,todo");
});

test("a failed run shows as failed, but not over an approved or published article", () => {
  const run = { state: "failed" as const, error: "x" };
  const f = articleFlow({ status: "briefed", hasContent: false, run });
  assert.equal(f.phase, "failed");
  assert.equal(states(f), "done,failed,todo,todo,todo");
  assert.equal(articleFlow({ status: "approved", hasContent: true, run }).phase, "approved");
  assert.equal(articleFlow({ status: "published", hasContent: true, run }).phase, "published");
});

test("an article with no text is never offered for review or publishing", () => {
  for (const status of ["drafted", "generated", "needs_review", "approved"]) {
    assert.equal(articleFlow({ status, hasContent: false, run: null }).phase, "briefed");
  }
});

test("a draft is in review; missing pictures are not shown as done", () => {
  const f = articleFlow({ status: "drafted", hasContent: true, run: { state: "done" } });
  assert.equal(f.phase, "review");
  assert.equal(states(f), "done,done,skipped,current,todo");
  assert.equal(states(articleFlow({ status: "published", hasContent: true, hasImages: true, run: null })), "done,done,done,done,done");
});

test("failures are put in plain words", () => {
  const raw = plainFailure({ state: "failed", error: "generation failed: boom", next: "check OPENROUTER_API_KEY" });
  assert.match(raw.message, /Something went wrong/);
  assert.match(raw.next, /Try again/);
  assert.equal(raw.detail, "generation failed: boom");
  const dup = plainFailure({ state: "failed", code: "existing_page", error: "article 12 'A' already covers this topic" });
  assert.equal(dup.existingId, 12);
  const key = plainFailure({ state: "failed", error: "The AI key was refused.", next: "Open Sites." });
  assert.deepEqual([key.message, key.next], ["The AI key was refused.", "Open Sites."]);
  assert.equal(isAiKeyProblem("ai_quota"), true);
  assert.equal(isAiKeyProblem("interrupted"), false);
  assert.equal(formatElapsed(65_000), "1 min 5 sec");
});

test("the next action agrees with the approve card", () => {
  assert.deepEqual(reviewCopy(3, false), {
    title: "Fix these points, then approve",
    text: "3 things to fix before this can be approved.",
    button: "See what to fix",
  });
  assert.match(reviewCopy(1, true).text, /^1 thing to fix/);
  assert.match(reviewCopy(0, false).title, /read it, then approve/);
});

test("the main publish button does what the site is set to do", () => {
  const live = publishChoices("wordpress", "publish");
  assert.deepEqual([live.main.mode, live.main.label], ["publish", "Publish live on your site"]);
  assert.equal(live.other?.mode, "draft");
  const draft = publishChoices("wordpress", "");
  assert.deepEqual([draft.main.mode, draft.main.label], ["draft", "Send to WordPress as a draft"]);
  assert.equal(draft.other?.mode, "publish");
  const custom = publishChoices("custom", "draft");
  assert.deepEqual([custom.main.mode, custom.main.label, custom.other], ["publish", "Publish", null]);
  assert.equal(publishChoices("", "publish").main.mode, "draft");
});

test("a new article is only promised a review when a person really approves it", () => {
  assert.match(approvalPromise("off", null, false), /You read it, approve it/);
  assert.match(approvalPromise("review", true, false), /You read and approve it/);
  assert.match(approvalPromise("autopilot", true, true), /waits for your approval/);
  assert.match(approvalPromise("autopilot", false, true), /published on schedule without you reading it/);
  assert.match(approvalPromise("autopilot", null, false), /without you reading it/);
});

test("a rejected article is neither waiting for review nor half written", () => {
  const { phase, steps } = articleFlow({ status: "rejected", hasContent: true, run: null });
  assert.equal(phase, "rejected");
  assert.equal(steps.find((s) => s.key === "review")?.state, "done");
  assert.equal(steps.find((s) => s.key === "publish")?.state, "skipped");
});
