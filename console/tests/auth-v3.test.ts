// Console accounts (docs/auth-improvements-plan.md): v3 token parse/tamper, strength meter, show/hide eye,
// and the reset redirect guard.
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parseToken, signedPayloadV3 } from "../lib/users.ts";
import { sessionUser } from "../lib/edge-session.ts";
import { passwordStrength } from "../lib/password-strength.ts";
import { safePostResetPath } from "../lib/safe-next.ts";

const SECRET = "test-secret-test-secret-test-secret-123456";

function v3(exp: number, user: { name: string; role: "client" | "reviewer" | "owner" }, sv = 1, secret = SECRET): string {
  const sig = createHmac("sha256", secret).update(signedPayloadV3(exp, user, sv)).digest("hex");
  return `v3.${exp}.${user.name}.${user.role}.${sv}.${sig}`;
}

test("v3 carries the user, role and session_version and the edge verifies it", async () => {
  const exp = Math.floor(Date.now() / 1000) + 3600;
  const token = v3(exp, { name: "sara", role: "reviewer" }, 4);
  const parsed = parseToken(token);
  assert.equal(parsed?.version, "v3");
  assert.deepEqual(parsed?.user, { name: "sara", role: "reviewer", sv: 4 });
  assert.deepEqual(await sessionUser(token, SECRET), { name: "sara", role: "reviewer" });
});

test("tampering with a v3 token breaks the signature", async () => {
  const exp = Math.floor(Date.now() / 1000) + 3600;
  const good = v3(exp, { name: "sara", role: "reviewer" }, 4);
  const [, e, name, role, sv, sig] = good.split(".");
  assert.equal(await sessionUser(`v3.${e}.${name}.owner.${sv}.${sig}`, SECRET), null);
  assert.equal(await sessionUser(`v3.${e}.${name}.${role}.5.${sig}`, SECRET), null);
  assert.equal(await sessionUser(`v3.${Number(e) + 60}.${name}.${role}.${sv}.${sig}`, SECRET), null);
  assert.equal(await sessionUser(v3(exp, { name: "sara", role: "reviewer" }, 4, "another-secret-another-secret-12345"), SECRET), null);
  // malformed versions are refused before any signature check
  assert.equal(parseToken(`v3.${e}.${name}.${role}.0.${sig}`), null);
  assert.equal(parseToken(`v3.${e}.${name}.${role}.x.${sig}`), null);
  assert.equal(parseToken(`v3.${e}.${name}.root.${sv}.${sig}`), null);
  assert.equal(parseToken(`v3.${e}.${name}.${role}.${sig}`), null);
});

test("v1 and v2 tokens keep working alongside v3", async () => {
  const exp = Math.floor(Date.now() / 1000) + 3600;
  const v1 = createHmac("sha256", SECRET).update(`v1.${exp}.console-session`).digest("hex");
  assert.deepEqual(await sessionUser(`v1.${exp}.${v1}`, SECRET), { name: "operator", role: "owner" });
  const v2Payload = `v2.${exp}.sara.reviewer.console-session`;
  const v2 = createHmac("sha256", SECRET).update(v2Payload).digest("hex");
  assert.deepEqual(await sessionUser(`v2.${exp}.sara.reviewer.${v2}`, SECRET), { name: "sara", role: "reviewer" });
});

test("password strength grows with length and variety", () => {
  assert.equal(passwordStrength("").score, 0);
  assert.equal(passwordStrength("short").label, "Weak");
  assert.equal(passwordStrength("twelvecharss").label, "Fair");
  assert.equal(passwordStrength("TwelveChars1").label, "Good");
  assert.equal(passwordStrength("Long-Unique-Passphrase-2026!").label, "Strong");
  assert.ok(passwordStrength("abc").hints.length > 0);
});

test("the show/hide password control keeps focus and exposes aria-pressed", () => {
  const path = fileURLToPath(new URL("../components/password-field.tsx", import.meta.url));
  const src = readFileSync(path, "utf8");
  assert.match(src, /type=\{visible \? "text" : "password"\}/);
  assert.match(src, /aria-pressed=\{visible\}/);
  assert.match(src, /onMouseDown=\{\(event\) => event\.preventDefault\(\)\}/);
  assert.match(src, /EyeOff/);
  assert.match(src, /<Eye /);
});

test("the login form has no personal-example placeholders", () => {
  const path = fileURLToPath(new URL("../app/login/page.tsx", import.meta.url));
  const src = readFileSync(path, "utf8");
  assert.doesNotMatch(src, /placeholder=/i);
  assert.doesNotMatch(src, /owais/i);
});

test("reset redirects stay on the same origin and never loop to /login", () => {
  assert.equal(safePostResetPath("/articles/12?tab=seo"), "/articles/12?tab=seo");
  assert.equal(safePostResetPath("/login/reset?token=x"), "/");
  assert.equal(safePostResetPath("/login"), "/");
  assert.equal(safePostResetPath("//evil.com"), "/");
  assert.equal(safePostResetPath("https://evil.com"), "/");
  assert.equal(safePostResetPath(""), "/");
});
