import { test } from "node:test";
import assert from "node:assert/strict";
import { safeNextPath } from "../lib/safe-next.ts";

test("safeNextPath keeps a normal relative path", () => {
  assert.equal(safeNextPath("/articles/42?ok=1"), "/articles/42?ok=1");
});

test("safeNextPath rejects absolute and protocol-relative targets", () => {
  assert.equal(safeNextPath("https://evil.example/"), "/");
  assert.equal(safeNextPath("//evil.example/"), "/");
  assert.equal(safeNextPath("/\\evil.example"), "/");
});

test("safeNextPath rejects control characters", () => {
  assert.equal(safeNextPath("/x\u0000y"), "/");
});

test("safeNextPath defaults to /", () => {
  assert.equal(safeNextPath(null), "/");
  assert.equal(safeNextPath(""), "/");
});
