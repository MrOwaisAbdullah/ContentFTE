import { test } from "node:test";
import assert from "node:assert/strict";
import { reviewBadge, reviewView, type ReviewRaw } from "../lib/review.ts";

const scores = { accuracy: 95, depth: 72, seo: 90, voice: 91, originality: 90, citability: 90 };
const full: ReviewRaw = {
  state: "current", verdict: "revise", overall: 88, scores, by: "Claude", kind: "assistant", rounds_used: 1,
  evidence: { depth: { score: 72, reason: "The cost part is thin.", quotes: ["It costs 4,500 rupees"] } },
  fixes: [{ score: "depth", observation: "One price only", change: "Compare over five years" }],
};

test("a review shows its verdict, who made it, and the low score", () => {
  const v = reviewView(full)!;
  assert.equal(v.headline, "Changes asked for: 88 out of 100");
  assert.match(v.detail, /by Claude/);
  assert.deepEqual(v.scores.filter((s) => s.low).map((s) => s.name), ["Detail"]);
  assert.equal(v.scores.find((s) => s.key === "depth")!.quote, "It costs 4,500 rupees");
  assert.deepEqual(v.fixes, [{ name: "Detail", seen: "One price only", change: "Compare over five years" }]);
});

test("a reviewer who also wrote parts of the text says so", () => {
  assert.match(reviewView({ ...full, wrote_text: true })!.detail, /also wrote parts/);
  assert.doesNotMatch(reviewView(full)!.detail, /also wrote/);
  assert.doesNotMatch(reviewView({ ...full, wrote_text: true, state: "stale" })!.detail, /also wrote/, "about another text");
});

test("a review of an older text never looks ready", () => {
  const v = reviewView({ ...full, state: "stale", verdict: null })!;
  assert.equal(v.tone, "warn");
  assert.match(v.headline, /before the last change/);
  assert.equal(reviewBadge({ state: "stale", verdict: null }), "Changed since review");
});

test("no review: said only where one is needed", () => {
  assert.equal(reviewView(null), null);
  assert.equal(reviewView({ state: "none", required: false }), null);
  assert.equal(reviewView({ state: "none", required: true })!.headline, "Not reviewed yet");
  assert.equal(reviewBadge({ state: "none" }), "");
  assert.equal(reviewBadge({ state: "current", verdict: "ready" }), "Ready for you");
  assert.equal(reviewBadge({ state: "current", verdict: "needs_decision" }), "Your decision");
});
