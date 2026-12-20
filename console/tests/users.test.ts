// CON-13: named users, roles and the v2 session token.
import { test, mock } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { parseToken, parseUsers, roleAllows, signedPayloadV2 } from "../lib/users.ts";
import { sessionUser } from "../lib/edge-session.ts";

const SECRET = "test-secret-test-secret-test-secret-123456";

test("CONSOLE_USERS keeps only well-formed users", () => {
  const users = parseUsers(JSON.stringify([
    { name: "Owais", role: "owner", password: "x".repeat(12) },
    { name: "sara", role: "reviewer", password: "sha256:ab" },
    { name: "bad name", role: "owner", password: "p" },
    { name: "eve", role: "admin", password: "p" },
    { name: "owais", role: "client", password: "dup" },
  ]));
  assert.deepEqual(users.map((u) => [u.name, u.role]), [["owais", "owner"], ["sara", "reviewer"]]);
  assert.deepEqual(parseUsers("not json"), []);
});

test("roles are ranked client < reviewer < owner", () => {
  assert.ok(roleAllows("owner", "reviewer"));
  assert.ok(roleAllows("reviewer", "reviewer"));
  assert.ok(!roleAllows("reviewer", "owner"));
  assert.ok(!roleAllows("client", "reviewer"));
});

test("a v2 token names its user at the edge; tampering with the role breaks it", async () => {
  const exp = Math.floor(Date.now() / 1000) + 3600;
  const user = { name: "sara", role: "reviewer" as const };
  const sig = createHmac("sha256", SECRET).update(signedPayloadV2(exp, user)).digest("hex");
  assert.deepEqual(await sessionUser(`v2.${exp}.sara.reviewer.${sig}`, SECRET), user);
  assert.equal(await sessionUser(`v2.${exp}.sara.owner.${sig}`, SECRET), null);
  assert.equal(parseToken(`v2.${exp}.sara.root.${sig}`), null);
  // the legacy v1 token is the shared operator (owner)
  const v1 = createHmac("sha256", SECRET).update(`v1.${exp}.console-session`).digest("hex");
  assert.deepEqual(await sessionUser(`v1.${exp}.${v1}`, SECRET), { name: "operator", role: "owner" });
});

test("the guard refuses a role below what the action needs", async () => {
  let who = { name: "carl", role: "client" };
  mock.module("../lib/session.ts", { namedExports: { requireSession: async () => who } });
  mock.module("../lib/instances.ts", { namedExports: { currentInstance: async () => ({ name: "default" }) } });
  mock.module("../lib/flash-redirect.ts", {
    namedExports: {
      redirect: (url: string) => {
        throw Object.assign(new Error("redirect"), { url });
      },
    },
  });
  const { requireOperator } = await import("../lib/guard.ts");
  const f = new FormData();
  await assert.rejects(requireOperator(f, "/articles", "reviewer"), (e: { url: string }) =>
    /carl%20\(client\)%20cannot%20do%20this/.test(e.url));
  who = { name: "sara", role: "reviewer" };
  await requireOperator(f, "/articles", "reviewer");
  await assert.rejects(requireOperator(f), (e: { url: string }) => /needs%20the%20owner%20role/.test(e.url));
});
