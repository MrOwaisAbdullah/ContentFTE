import { test } from "node:test";
import assert from "node:assert/strict";
import { ENGINE_TYPES, ENGINE_TYPE_INFO, SECRET_SETTINGS, TEXT_SETTINGS, parseEngineType } from "../lib/engine-presets.ts";

test("only the two kinds parse, and each has copy", () => {
  assert.equal(parseEngineType("saas"), "saas");
  assert.equal(parseEngineType("isolated"), undefined);
  for (const t of ENGINE_TYPES) assert.ok(ENGINE_TYPE_INFO[t].label && ENGINE_TYPE_INFO[t].bullets.length);
});

test("the shared services hold no AI key: that is saved on each engine", () => {
  const names = [...SECRET_SETTINGS, ...TEXT_SETTINGS].map((s) => s.name);
  assert.ok(!names.includes("GEMINI_API_KEY") && !names.includes("GFR_BASE_URL"));
  assert.ok(names.includes("TAVILY_API_KEY"));
});
