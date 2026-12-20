import "server-only";
import { createHash, createHmac, timingSafeEqual } from "node:crypto";
import { cookies } from "next/headers";
import { accountApi } from "./account-api";
import { consoleUsers, operatorPassword, sessionSecret } from "./env";
import {
  isRole,
  parseToken,
  type SessionTokenUser,
  type SessionUser,
  SHARED_OPERATOR,
  signedPayloadV2,
  signedPayloadV3,
} from "./users";

const COOKIE = "console_session";
const MAX_AGE_S = 60 * 60 * 24 * 7; // 7 days

/** How long a database session check is trusted before asking the engine again (plan: ~30 seconds). */
export const SESSION_CACHE_MS = 30_000;
const SESSION_CHECK_TIMEOUT_MS = 4_000;

function hmac(payload: string): string {
  return createHmac("sha256", sessionSecret()).update(payload).digest("hex");
}

/** A v2 token for an env user, or a v3 token for a database account (carries its `session_version`).
 *  The edge middleware verifies it with lib/edge-session.ts. */
export function createSessionToken(now = Date.now(), user: SessionTokenUser = SHARED_OPERATOR): string {
  const expiresAt = Math.floor(now / 1000) + MAX_AGE_S;
  if (Number.isInteger(user.sv) && (user.sv as number) >= 1) {
    const sv = user.sv as number;
    return `v3.${expiresAt}.${user.name}.${user.role}.${sv}.${hmac(signedPayloadV3(expiresAt, user, sv))}`;
  }
  return `v2.${expiresAt}.${user.name}.${user.role}.${hmac(signedPayloadV2(expiresAt, user))}`;
}

/** The signed-in user of a token (v1 = legacy shared operator, v2 = env user, v3 = database account),
 *  or null. Signature and expiry are checked here; v3 is additionally checked against the engine
 *  by `currentUser()`. */
export function readSessionToken(token: string | undefined): SessionTokenUser | null {
  const parsed = parseToken(token);
  if (!parsed || parsed.exp * 1000 <= Date.now()) return null;
  const expected = Buffer.from(hmac(parsed.signed));
  const got = Buffer.from(parsed.sig);
  if (expected.length !== got.length || !timingSafeEqual(expected, got)) return null;
  if (parsed.version === "v3") return parsed.user; // engine check happens in currentUser()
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

interface AccountSessionResponse {
  exists: boolean;
  valid: boolean;
  name?: string;
  role?: string;
  email?: string;
  session_version?: number;
  disabled?: boolean;
}

const sessionCache = new Map<string, { at: number; value: SessionTokenUser | null }>();

/** Check a v3 session against the engine, cached for 30 seconds per user + session_version. */
export async function liveAccountSession(
  name: string,
  sv: number,
  now = Date.now(),
): Promise<SessionTokenUser | null> {
  const key = `${name}:${sv}`;
  const hit = sessionCache.get(key);
  if (hit && now - hit.at < SESSION_CACHE_MS) return hit.value;
  try {
    const state = await accountApi<AccountSessionResponse>(
      `/session?name=${encodeURIComponent(name)}&version=${sv}`,
      { timeoutMs: SESSION_CHECK_TIMEOUT_MS },
    );
    const value =
      state.exists &&
      state.valid &&
      state.name === name &&
      state.session_version === sv &&
      !state.disabled &&
      isRole(state.role)
        ? ({ name: state.name, role: state.role, sv } as SessionTokenUser)
        : null;
    sessionCache.set(key, { at: now, value });
    return value;
  } catch {
    return null; // fail closed for database accounts when the engine is unreachable
  }
}

/** Test seam: forget cached session checks. */
export function clearSessionCache(): void {
  sessionCache.clear();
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

/** The env user these credentials sign in as, or null. With CONSOLE_USERS set only named users can sign in;
 *  otherwise the shared OPERATOR_PASSWORD signs in as the owner "operator" (username ignored).
 *  Database accounts are checked first by `actions/auth.ts` via the engine. */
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

export async function currentUser(): Promise<SessionTokenUser | null> {
  const store = await cookies();
  const parsed = readSessionToken(store.get(COOKIE)?.value);
  if (!parsed) return null;
  if (parsed.sv !== undefined) {
    return liveAccountSession(parsed.name, parsed.sv);
  }
  return parsed;
}

export async function verifySession(): Promise<boolean> {
  return (await currentUser()) !== null;
}

export async function requireSession(): Promise<SessionTokenUser> {
  const { redirect } = await import("next/navigation");
  const user = await currentUser();
  if (!user) redirect("/login");
  return user as SessionTokenUser;
}

export async function setSessionCookie(user: SessionTokenUser = SHARED_OPERATOR): Promise<void> {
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
