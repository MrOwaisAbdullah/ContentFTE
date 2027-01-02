import { test } from "node:test";
import assert from "node:assert/strict";
import { SECRET_SETTINGS, TEXT_SETTINGS } from "../lib/engine-presets.ts";

test("the shared keys include the Gemini key and the router address", () => {
  const names = [...SECRET_SETTINGS, ...TEXT_SETTINGS].map((s) => s.name);
  for (const name of ["GEMINI_API_KEY", "GFR_BASE_URL", "TAVILY_API_KEY"]) assert.ok(names.includes(name), name);
  assert.ok(!TEXT_SETTINGS.some((s) => s.name === "GEMINI_API_KEY"), "the key is a secret field");
});
