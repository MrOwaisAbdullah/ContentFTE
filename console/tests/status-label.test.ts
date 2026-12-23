import { test } from "node:test";
import assert from "node:assert/strict";
import { statusLabel } from "../lib/status-label.ts";

test("article statuses get plain names", () => {
  assert.equal(statusLabel("briefed"), "Not written yet");
  assert.equal(statusLabel("generating"), "Being written");
  assert.equal(statusLabel("drafted"), "Ready to review");
  assert.equal(statusLabel("generated"), "Ready to review");
  assert.equal(statusLabel("needs_review"), "Needs changes");
  assert.equal(statusLabel("approved"), "Approved");
  assert.equal(statusLabel("published"), "Published");
  assert.equal(statusLabel("rejected"), "Rejected");
});

test("unknown statuses: underscores become spaces, first letter capital", () => {
  assert.equal(statusLabel("queued"), "Queued");
  assert.equal(statusLabel("in_progress"), "In progress");
  assert.equal(statusLabel("some_new_state"), "Some new state");
});

test("empty or missing status gives an empty label", () => {
  assert.equal(statusLabel(""), "");
  assert.equal(statusLabel(undefined as unknown as string), "");
});
