// The single automation choice (lib/automation.ts) must agree with what lib/scheduler.py actually does.
import { test } from "node:test";
import assert from "node:assert/strict";
import { automationOf, automationSettings, parseAutomation, AUTOMATION_LEVELS } from "../lib/automation.ts";

test("a site the scheduler never touches reads as off", () => {
  assert.equal(automationOf({}), "off");
  assert.equal(automationOf(null), "off");
  // the old 'autonomous' switches without scheduler.enabled did nothing, so they are off
  assert.equal(automationOf({ auto_publish: true, require_approval: false }), "off");
  assert.equal(automationOf({ scheduler: { enabled: true }, posting_frequency: "manual" }), "off");
});

test("review vs autopilot follows the scheduler's own rule", () => {
  assert.equal(automationOf({ scheduler: { enabled: true } }), "review");
  assert.equal(automationOf({ scheduler: { enabled: true }, auto_publish: true }), "review");
  assert.equal(automationOf({ scheduler: { enabled: true }, auto_publish: true, require_approval: false }), "autopilot");
});

test("every level round-trips through the settings it writes", () => {
  for (const level of AUTOMATION_LEVELS) {
    assert.equal(automationOf({ posting_frequency: "daily", ...automationSettings(level) }), level);
  }
  assert.deepEqual(automationSettings("off"), {
    scheduler: { enabled: false },
    require_approval: true,
    auto_publish: false,
  });
});

test("only known levels parse", () => {
  assert.equal(parseAutomation("autopilot"), "autopilot");
  assert.equal(parseAutomation("auto"), undefined);
  assert.equal(parseAutomation(null), undefined);
});
