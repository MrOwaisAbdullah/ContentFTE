// Console users and roles (CON-13). Pure: no next/* and no Node-only imports, so the edge middleware, the
// server and node:test can all use it.
//
// CONSOLE_USERS (JSON) turns on named logins:
//   [{"name":"owais","role":"owner","password":"..."},{"name":"sara","role":"reviewer","password":"sha256:<hex>"}]
// Without it the console keeps the single shared OPERATOR_PASSWORD, signed in as "operator" with the owner role.
//
// Roles, lowest to highest - each can do everything the one before it can:
//   client   - read-only: sees articles, reports and queues; changes nothing
//   reviewer - works the content: add keywords, generate, edit, stage images, approve / send back
//   owner    - everything else: publish to the live site, refresh, delete, run stages, sites, keys, instances

export type Role = "client" | "reviewer" | "owner";
export const ROLES: readonly Role[] = ["client", "reviewer", "owner"];

export interface SessionUser {
  name: string;
  role: Role;
}

export interface EngineAccount {
  id: number;
  name: string;
  email: string;
  role: Role;
  disabled: boolean;
  has_password?: boolean;
  session_version: number;
  last_login_at: string | null;
  created_at: string | null;
}

export interface SessionTokenUser extends SessionUser {
  /** v3 only: the database account's `session_version` at sign-in. */
  sv?: number;
}

export interface ConsoleUser extends SessionUser {
  password: string; // plain, or "sha256:<hex>"
}

export const SHARED_OPERATOR: SessionUser = { name: "operator", role: "owner" };
const NAME_RE = /^[a-z0-9][a-z0-9_.-]{0,39}$/;

export function isRole(v: unknown): v is Role {
  return typeof v === "string" && (ROLES as readonly string[]).includes(v);
}

export function roleAllows(role: Role, need: Role): boolean {
  return ROLES.indexOf(role) >= ROLES.indexOf(need);
}

/** Valid entries of CONSOLE_USERS; anything malformed is dropped (never a half-configured login). */
export function parseUsers(raw: string | undefined): ConsoleUser[] {
  if (!raw || !raw.trim()) return [];
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(data)) return [];
  const out: ConsoleUser[] = [];
  const seen = new Set<string>();
  for (const item of data) {
    if (!item || typeof item !== "object") continue;
    const r = item as Record<string, unknown>;
    const name = String(r.name ?? "").trim().toLowerCase();
    const password = String(r.password ?? "");
    if (!NAME_RE.test(name) || seen.has(name) || !isRole(r.role) || !password) continue;
    seen.add(name);
    out.push({ name, role: r.role, password });
  }
  return out;
}

/** The signed part of a v2 session token. */
export function signedPayloadV2(expSeconds: number, user: SessionUser): string {
  return `v2.${expSeconds}.${user.name}.${user.role}.console-session`;
}

/** The signed part of a v3 session token (database account, carrying its session_version). */
export function signedPayloadV3(expSeconds: number, user: SessionUser, sessionVersion: number): string {
  return `v3.${expSeconds}.${user.name}.${user.role}.${sessionVersion}.console-session`;
}

export interface ParsedToken {
  version: "v1" | "v2" | "v3";
  exp: number;
  user: SessionTokenUser;
  signed: string;
  sig: string;
}

/** Split a session token (v1 = the shared operator, v2 = an env user, v3 = a database account).
 *  Signature NOT checked here. v3 tokens are additionally checked against the engine by the server. */
export function parseToken(token: string | undefined): ParsedToken | null {
  if (!token) return null;
  const parts = token.split(".");
  if (parts[0] === "v1" && parts.length === 3) {
    const exp = Number(parts[1]);
    if (!Number.isFinite(exp)) return null;
    return { version: "v1", exp, user: SHARED_OPERATOR, signed: `v1.${exp}.console-session`, sig: parts[2] };
  }
  if (parts[0] === "v2" && parts.length === 5) {
    const exp = Number(parts[1]);
    const [name, role] = [parts[2], parts[3]];
    if (!Number.isFinite(exp) || !NAME_RE.test(name) || !isRole(role)) return null;
    const user = { name, role };
    return { version: "v2", exp, user, signed: signedPayloadV2(exp, user), sig: parts[4] };
  }
  if (parts[0] === "v3" && parts.length === 6) {
    const exp = Number(parts[1]);
    const [name, role] = [parts[2], parts[3]];
    const sv = Number(parts[4]);
    if (!Number.isFinite(exp) || !Number.isInteger(sv) || sv < 1) return null;
    if (!NAME_RE.test(name) || !isRole(role)) return null;
    const user: SessionTokenUser = { name, role, sv };
    return { version: "v3", exp, user, signed: signedPayloadV3(exp, user, sv), sig: parts[5] };
  }
  return null;
}
