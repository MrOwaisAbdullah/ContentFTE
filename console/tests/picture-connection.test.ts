import assert from "node:assert/strict";
import { test } from "node:test";
import { needsPictureService, pictureConnection, plainPictureProblem, stageImagesMessage } from "../lib/image-result";

test("the missing half of the picture connection is named", () => {
  const none = { ai: false, stock: false };
  assert.equal(pictureConnection({ ...none, account: true, token: false }).button, "Add the API token");
  assert.equal(pictureConnection({ ...none, account: false, token: true }).button, "Add the account ID");
  assert.equal(pictureConnection({ ...none, account: false, token: false }).button, "Connect a picture service");
  assert.equal(pictureConnection(none).ready, false, "an engine that does not say which half");
  for (const ok of [undefined, { ai: true, stock: false }, { ai: false, stock: true }]) assert.equal(pictureConnection(ok).ready, true);
});

test("the engine's reason is read as a missing connection in every form", () => {
  const half = "no image provider credentials (the Cloudflare account ID is saved, CLOUDFLARE_API_TOKEN is missing)";
  assert.ok(needsPictureService(half));
  assert.match(plainPictureProblem(half), /API token is missing/);
  assert.match(plainPictureProblem("no image provider credentials (CLOUDFLARE_API_TOKEN / PEXELS_API_KEY)"), /no picture service is connected/);
});

test("a refused key and a used-up limit are said once, in words", () => {
  const refused = "featured: All image generation services failed (Cloudflare refused the saved API token or account ID); inpost[Why?]: No in-post image available: stock failed (Cloudflare refused the saved API token or account ID).";
  assert.match(plainPictureProblem(refused), /^Cloudflare refused the saved API token/);
  const twice = stageImagesMessage({ images: 0, errors: refused.split("; ") }).err ?? "";
  assert.equal(twice.match(/Cloudflare refused/g)?.length, 1);
  assert.match(plainPictureProblem("featured: All image generation services failed (the Cloudflare limit is used up for now)"), /Try again later/);
  assert.equal(plainPictureProblem("featured: All image generation services failed; inpost[Why?]: No in-post image available: stock failed."), "the picture service gave no picture that fits");
});
