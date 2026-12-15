import { test } from "node:test";
import assert from "node:assert/strict";
import { canonicalFlash, flashMessageToSign } from "../lib/flash.ts";
import { flashSignature, validFlash } from "../lib/flash-verify.ts";

const secret = "test-secret";

test("validFlash accepts a matching signature", async () => {
  const params = new URLSearchParams("ok=Saved");
  const canonical = canonicalFlash(params);
  const ts = "1000";
  const sig = await flashSignature(secret, ts, canonical);
  assert.equal(await validFlash(canonical, ts, sig, secret, 1000 * 1000), true);
});

test("validFlash rejects a wrong signature", async () => {
  const params = new URLSearchParams("ok=Saved");
  const canonical = canonicalFlash(params);
  assert.equal(await validFlash(canonical, "1000", "deadbeef", secret, 1000 * 1000), false);
});

test("validFlash rejects stale timestamps", async () => {
  const params = new URLSearchParams("ok=Saved");
  const canonical = canonicalFlash(params);
  const ts = "1000";
  const sig = await flashSignature(secret, ts, canonical);
  assert.equal(await validFlash(canonical, ts, sig, secret, (1000 + 300) * 1000), false);
});

test("flashMessageToSign includes the canonical body", () => {
  assert.match(flashMessageToSign(1, "ok=Saved"), /ok=Saved/);
});
