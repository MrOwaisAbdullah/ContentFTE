import { test } from "node:test";
import assert from "node:assert/strict";
import { normalizeScores, qualityLabel, scoreBand, gateStatus } from "../lib/scores.ts";

test("normalizeScores legacy quality key", () => {
  const s = normalizeScores({ quality: 94.0 });
  assert.equal(s.overall, 94.0);
  assert.equal(s.hasSubScores, false);
});

test("normalizeScores eval-gated shape", () => {
  const s = normalizeScores({ overall: 88, sub_scores: { accuracy: 90, depth: 85 } });
  assert.equal(s.overall, 88);
  assert.equal(s.subScores.accuracy, 90);
});

test("normalizeScores handles null/undefined", () => {
  assert.equal(normalizeScores(null).overall, null);
  assert.equal(normalizeScores(undefined).overall, null);
});

test("qualityLabel legacy", () => {
  const s = normalizeScores({ quality: 94.0 });
  assert.match(qualityLabel(s, "approved"), /94\/100/);
  assert.match(qualityLabel(s, "approved"), /sub-scores not recorded/);
});

test("qualityLabel null", () => {
  const s = normalizeScores(null);
  assert.equal(qualityLabel(s, "published"), "Not scored (legacy run)");
  assert.equal(qualityLabel(s, "drafted"), "Not scored");
});

test("scoreBand", () => {
  assert.equal(scoreBand(95), "pass");
  assert.equal(scoreBand(80), "warn");
  assert.equal(scoreBand(70), "fail");
});

test("gateStatus", () => {
  assert.equal(gateStatus(null, {}), "unknown");
  assert.equal(gateStatus(95, { accuracy: 75 }), "not_clear");
  assert.equal(gateStatus(95, { accuracy: 85, depth: 90, seo: 90, voice: 90, originality: 90, citability: 90 }), "clear");
});
// SEO-09 cap: the engine compares min(reported overall, mean(sub-scores) + 5) against 90.
const SUBS_82 = { accuracy: 82, depth: 82, seo: 82, voice: 82, originality: 82, citability: 82 };

test("effectiveOverall caps a self-reported overall at the sub-score mean + tolerance", async () => {
  const { effectiveOverall } = await import("../lib/scores.ts");
  assert.equal(effectiveOverall(95, SUBS_82), 87);
  assert.equal(effectiveOverall(84, SUBS_82), 84);            // below the cap: unchanged
  assert.equal(effectiveOverall(95, { accuracy: 82 }), 95);   // partial sub-scores: no cap, like the engine
  assert.equal(effectiveOverall(null, SUBS_82), null);
});

test("a 95 over sub-scores averaging 82 is NOT gate clear (the engine refuses it)", async () => {
  const { evalVerdict } = await import("../lib/scores.ts");
  const v = evalVerdict(95, SUBS_82);
  assert.equal(v.pass, false);
  assert.match(v.failures[0], /overall 87 < 90 \(reported 95/);
  assert.equal(gateStatus(95, SUBS_82), "not_clear");
  assert.match(qualityLabel(normalizeScores({ overall: 95, sub_scores: SUBS_82 }), "drafted"), /below gate/);
});

test("qualityLabel says below gate when one sub-score misses the floor", () => {
  const subs = { accuracy: 95, depth: 95, seo: 95, voice: 95, originality: 95, citability: 70 };
  assert.match(qualityLabel(normalizeScores({ overall: 92, sub_scores: subs }), "drafted"), /below gate/);
  const ok = { accuracy: 92, depth: 92, seo: 92, voice: 92, originality: 92, citability: 92 };
  assert.match(qualityLabel(normalizeScores({ overall: 93, sub_scores: ok }), "drafted"), /gate clear/);
});
