import "server-only";
import { createHash, createHmac, timingSafeEqual } from "node:crypto";
import { cookies } from "next/headers";
import { consoleUsers, operatorPassword, sessionSecret } from "./env";
import { parseToken, type SessionUser, SHARED_OPERATOR, signedPayloadV2 } from "./users";

const COOKIE = "console_session";
const MAX_AGE_S = 60 * 60 * 24 * 7; // 7 days

function hmac(payload: string): string {
  return createHmac("sha256", sessionSecret()).update(payload).digest("hex");
}

/** A v2 token naming the user and role (CON-13); the edge middleware verifies it with lib/edge-session.ts. */
export function createSessionToken(now = Date.now(), user: SessionUser = SHARED_OPERATOR): string {
  const expiresAt = Math.floor(now / 1000) + MAX_AGE_S;
  return `v2.${expiresAt}.${user.name}.${user.role}.${hmac(signedPayloadV2(expiresAt, user))}`;
}

/** The signed-in user of a token (a legacy v1 token = the shared operator), or null. */
export function readSessionToken(token: string | undefined): SessionUser | null {
  const parsed = parseToken(token);
  if (!parsed || parsed.exp * 1000 <= Date.now()) return null;
  const expected = Buffer.from(hmac(parsed.signed));
  const got = Buffer.from(parsed.sig);
  if (expected.length !== got.length || !timingSafeEqual(expected, got)) return null;
  // A named user removed from CONSOLE_USERS (or demoted) loses access on the next request, not in 7 days.
  if (parsed.version === "v2") {
    const users = consoleUsers();
    if (users.length) {
      const live = users.find((u) => u.name === parsed.user.name);
      return live ? { name: live.name, role: live.role } : null;
    }
    return parsed.user.name === SHARED_OPERATOR.name ? SHARED_OPERATOR : null;
  }
  return consoleUsers().length ? null : SHARED_OPERATOR; // shared-password tokens end once named users exist
}

export function verifySessionToken(token: string | undefined): boolean {
  return readSessionToken(token) !== null;
}

function sameSecret(input: string, stored: string): boolean {
  const a = createHash("sha256").update(input).digest();
  const b = stored.startsWith("sha256:")
    ? Buffer.from(stored.slice(7).trim().toLowerCase(), "hex")
    : createHash("sha256").update(stored).digest();
  return a.length === b.length && timingSafeEqual(a, b);
}

/** The user these credentials sign in as, or null. With CONSOLE_USERS set only named users can sign in;
 *  otherwise the shared OPERATOR_PASSWORD signs in as the owner "operator" (username ignored). */
export function authenticate(username: string, password: string): SessionUser | null {
  const users = consoleUsers();
  if (users.length) {
    const name = (username || "").trim().toLowerCase();
    const user = users.find((u) => u.name === name);
    // compare even for an unknown name, so a wrong name and a wrong password take the same time
    const ok = sameSecret(password, user ? user.password : "x".repeat(32));
    return user && ok ? { name: user.name, role: user.role } : null;
  }
  return sameSecret(password, operatorPassword()) ? SHARED_OPERATOR : null;
}

/** @deprecated kept for callers of the single-password era; prefer authenticate(). */
export function passwordMatches(input: string): boolean {
  return authenticate("", input) !== null;
}

export async function currentUser(): Promise<SessionUser | null> {
  const store = await cookies();
  return readSessionToken(store.get(COOKIE)?.value);
}

export async function verifySession(): Promise<boolean> {
  return (await currentUser()) !== null;
}

export async function requireSession(): Promise<SessionUser> {
  const { redirect } = await import("next/navigation");
  const user = await currentUser();
  if (!user) redirect("/login");
  return user as SessionUser;
}

export async function setSessionCookie(user: SessionUser = SHARED_OPERATOR): Promise<void> {
  const store = await cookies();
  store.set(COOKIE, createSessionToken(Date.now(), user), {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: MAX_AGE_S,
  });
}

export async function clearSessionCookie(): Promise<void> {
  const store = await cookies();
  store.delete(COOKIE);
}
