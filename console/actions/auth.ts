"use server";

import { redirect } from "next/navigation";
import { accountApi, toSessionUser } from "@/lib/account-api";
import { authenticate, clearSessionCookie, setSessionCookie } from "@/lib/session";
import { createLimiter } from "@/lib/login-limit";
import { requestMeta } from "@/lib/request-meta";
import { safeNextPath } from "@/lib/safe-next";
import type { EngineAccount, SessionTokenUser } from "@/lib/users";

// Per-client and global caps on failed sign-ins (plan SEC-10). X-Forwarded-For
// is only trustworthy behind your own proxy, so the global cap also bounds an
// attacker who rotates it. The engine adds a per-name database lockout on top
// (10 failures in 15 minutes, docs/auth-improvements-plan.md).
const perClient = createLimiter({ max: 5, windowMs: 15 * 60_000 });
const fleetwide = createLimiter({ max: 40, windowMs: 15 * 60_000 });

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

interface EngineLoginResult {
  ok: boolean;
  reason?: string;
  user?: EngineAccount;
}

export async function loginAction(_prev: { error?: string } | null, formData: FormData) {
  const meta = await requestMeta();
  const key = meta.ip;
  const mine = perClient.status(key);
  const all = fleetwide.status("all");
  if (mine.blocked || all.blocked) {
    const mins = Math.max(1, Math.ceil(Math.max(mine.retryAfterMs, all.retryAfterMs) / 60_000));
    return { error: `Too many failed attempts. Try again in about ${mins} minute${mins === 1 ? "" : "s"}.` };
  }

  const password = String(formData.get("password") || "");
  const username = String(formData.get("username") || "").trim().toLowerCase();

  // Database accounts are decided by the database only. An unknown name falls back to CONSOLE_USERS
  // (and the shared OPERATOR_PASSWORD), so an env owner can always get in and claim the account.
  let user: SessionTokenUser | null = null;
  let dbReason: string | null = null;
  try {
    const result = await accountApi<EngineLoginResult>("/login", {
      json: { name: username, password, ip: meta.ip, user_agent: meta.userAgent },
    });
    if (result.ok && result.user) {
      user = toSessionUser(result.user);
    } else if (result.reason && result.reason !== "unknown") {
      dbReason = result.reason;
    }
  } catch {
    // Engine unreachable: environment users can still sign in (database users cannot).
  }
  if (!user && !dbReason) {
    user = authenticate(username, password);
  }

  if (!user) {
    perClient.fail(key);
    fleetwide.fail("all");
    await sleep(600); // flat delay on every failure
    if (dbReason === "locked") {
      return {
        error: "This account is locked after too many failed attempts. Try again in about 15 minutes.",
      };
    }
    if (dbReason === "disabled") {
      return { error: "This account is disabled. Ask an owner to re-enable it." };
    }
    // Deliberately generic: don't reveal whether the name exists or leak config names.
    return { error: "Incorrect sign-in details." };
  }

  perClient.reset(key);
  await setSessionCookie(user);
  redirect(safeNextPath(String(formData.get("next") || "/")));
}

export async function logoutAction() {
  await clearSessionCookie();
  redirect("/login");
}
