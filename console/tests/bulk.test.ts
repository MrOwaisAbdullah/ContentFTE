// Doing one thing to many rows: parts, progress, a stop when the engine is silent, and words that say what happened.
import { test } from "node:test";
import assert from "node:assert/strict";
import { cleanIds, nameList, outcome, parts, runInParts, type BulkAnswer } from "../lib/bulk.ts";
import { isOpenTopic, topicStatus } from "../lib/topic-status.ts";

const good = (ids: number[]): BulkAnswer => ({ done: ids.length, failed: 0, results: ids.map((id) => ({ id, label: `a${id}`, ok: true })) });
const NOUN = ["article", "articles"] as const;

test("long lists go in parts, one after the other, with progress", async () => {
  assert.deepEqual(parts([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]]);
  const sent: number[][] = [];
  const seen: number[] = [];
  const out = await runInParts([1, 2, 3, 4, 5], 2, async (ids) => (sent.push(ids), good(ids)), { onProgress: (n) => seen.push(n) });
  assert.deepEqual(sent, [[1, 2], [3, 4], [5]]);
  assert.deepEqual(seen, [2, 4, 5]);
  assert.deepEqual([out.done, out.failed], [5, 0]);
});

test("when a part gets no answer the rest is not sent, and every item is accounted for", async () => {
  let n = 0;
  const run = async (ids: number[]) => {
    if (++n === 2) throw new Error("timeout");
    return good(ids);
  };
  const out = await runInParts([1, 2, 3, 4, 5, 6], 2, run, { labelOf: (id) => `Post ${id}` });
  assert.equal(n, 2);
  assert.deepEqual([out.done, out.failed, out.results.length], [2, 4, 6]);
  assert.match(out.results[2].problem ?? "", /did not answer/);
  assert.deepEqual([out.results[5].label, out.results[5].problem], ["Post 6", "not tried"]);
});

test("a refusal of the only part changes nothing and says so", async () => {
  const out = await runInParts([1, 2], 25, async () => ({ done: 0, failed: 0, results: [], error: "this needs the owner role" }));
  assert.equal(outcome(out, NOUN, "deleted"), "Nothing was changed: this needs the owner role.");
});

test("the outcome reads like a sentence", () => {
  const answer = (done: number, failed: number): BulkAnswer => ({ done, failed, results: [] });
  assert.equal(outcome(answer(1, 0), NOUN, "approved"), "1 article approved.");
  assert.equal(outcome(answer(3, 2), NOUN, "approved"), "3 articles approved. 2 stayed as they were.");
  assert.equal(outcome(answer(0, 1), NOUN, "approved"), "Not approved.");
  assert.equal(outcome(answer(0, 4), NOUN, "deleted"), "None were deleted. 4 stayed as they were.");
  assert.equal(nameList(["Bins", "Lids"]), '"Bins" and "Lids"');
  assert.equal(nameList(["a", "b", "c", "d", "e"]), '"a", "b", "c" and 2 more');
});

test("only real ids reach the engine", () => {
  assert.deepEqual(cleanIds([3, 3, -1, 0, 1.5, "7", null, 9]), [3, 9]);
  assert.deepEqual(cleanIds("1,2"), []);
  assert.equal(cleanIds(Array.from({ length: 80 }, (_, i) => i + 1)).length, 50);
});

test("topics have names an owner understands", () => {
  assert.equal(topicStatus("researched"), "Waiting for you");
  assert.equal(topicStatus("retired"), "Rejected");
  assert.equal(topicStatus("some_new_state"), "Some new state");
  assert.ok(isOpenTopic("queued") && !isOpenTopic("drafted"));
});
