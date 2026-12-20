// Session-token verification for the edge runtime (middleware). Pure Web Crypto —
// no Node `crypto`, no next/* imports — so it runs at the edge and under node:test.
//
// Must stay in lock-step with lib/session.ts, which issues the token (format in lib/users.ts):
//   v1.<exp>.<hex HMAC-SHA256 of "v1.<exp>.console-session">                     (shared operator, legacy)
//   v2.<exp>.<user>.<role>.<hex HMAC-SHA256 of "v2.<exp>.<user>.<role>.console-session">   (env user, CON-13)
//   v3.<exp>.<user>.<role>.<session_version>.<hex HMAC-SHA256 of "...console-session">     (database account)
// The edge verifies signature and expiry only; the server re-checks v3's session_version against the engine.
import { parseToken, type SessionUser } from "./users";

function toHex(buf: ArrayBuffer): string {
  return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("");
}

function equalConstTime(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export async function sessionUser(
  token: string | undefined,
  secret: string | undefined,
  nowMs: number = Date.now(),
): Promise<SessionUser | null> {
  if (!token || !secret) return null;
  const parsed = parseToken(token);
  if (!parsed || parsed.exp * 1000 <= nowMs) return null;
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(parsed.signed));
  // The edge only exposes name + role; v3's session_version is checked server-side again.
  return equalConstTime(toHex(sig), parsed.sig) ? { name: parsed.user.name, role: parsed.user.role } : null;
}

export async function validSessionToken(
  token: string | undefined,
  secret: string | undefined,
  nowMs: number = Date.now(),
): Promise<boolean> {
  return (await sessionUser(token, secret, nowMs)) !== null;
}
