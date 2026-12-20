"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { AccountApiError, accountApi, toSessionUser } from "@/lib/account-api";
import { requireRole } from "@/lib/guard";
import { requestMeta } from "@/lib/request-meta";
import { safePostResetPath } from "@/lib/safe-next";
import { clearSessionCookie, requireSession, setSessionCookie } from "@/lib/session";

export interface ActionResult {
  ok?: boolean;
  error?: string;
  message?: string;
  inviteUrl?: string;
  mailSent?: boolean;
}

interface EngineUserResponse {
  ok: boolean;
  user: Parameters<typeof toSessionUser>[0];
}

function failure(e: unknown): { error: string } {
  if (e instanceof AccountApiError) return { error: e.message };
  return { error: "Something went wrong. Try again." };
}

export async function forgotAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const identifier = String(formData.get("identifier") || "").trim().toLowerCase();
  if (!identifier) return { error: "Enter your user name or email." };
  const meta = await requestMeta();
  try {
    await accountApi("/forgot", { json: { identifier, base_url: meta.baseUrl } });
  } catch {
    // Always the same answer: no account enumeration, even when the engine is down.
  }
  return {
    ok: true,
    message: "If that account has an email on file, a reset link is on its way. The link is valid for 30 minutes.",
  };
}

export async function resetAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const token = String(formData.get("token") || "").trim();
  const password = String(formData.get("password") || "");
  const confirm = String(formData.get("confirm") || "");
  if (!token) return { error: "This link is missing its reset token. Request a new link." };
  if (password !== confirm) return { error: "The two passwords do not match." };
  if (password.length < 12) return { error: "Use at least 12 characters." };
  let user;
  try {
    const res = await accountApi<EngineUserResponse>("/reset", { json: { token, password } });
    user = toSessionUser(res.user);
  } catch (e) {
    return failure(e);
  }
  await setSessionCookie(user);
  redirect(safePostResetPath(String(formData.get("next") || "/")));
}

export async function changePasswordAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const session = await requireSession();
  if (session.sv === undefined) {
    return { error: "This account is managed by environment variables. Move it to the database first." };
  }
  const currentPassword = String(formData.get("current_password") || "");
  const newPassword = String(formData.get("password") || "");
  const confirm = String(formData.get("confirm") || "");
  if (!currentPassword) return { error: "Enter your current password." };
  if (newPassword !== confirm) return { error: "The two new passwords do not match." };
  if (newPassword.length < 12) return { error: "Use at least 12 characters." };
  try {
    const res = await accountApi<EngineUserResponse>("/change-password", {
      json: { name: session.name, current_password: currentPassword, new_password: newPassword },
      actor: session.name,
    });
    await setSessionCookie(toSessionUser(res.user));
  } catch (e) {
    return failure(e);
  }
  return { ok: true, message: "Password changed. Other sessions have been signed out." };
}

export async function changeEmailAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const session = await requireSession();
  if (session.sv === undefined) {
    return { error: "This account is managed by environment variables. Move it to the database first." };
  }
  const email = String(formData.get("email") || "").trim().toLowerCase();
  if (!email) return { error: "Enter an email address for password resets." };
  try {
    const res = await accountApi<EngineUserResponse>("/account/email", {
      json: { name: session.name, email },
      actor: session.name,
    });
    await setSessionCookie(toSessionUser(res.user));
  } catch (e) {
    return failure(e);
  }
  return { ok: true, message: "Email updated." };
}

export async function signOutEverywhereAction(): Promise<void> {
  const session = await requireSession();
  if (session.sv !== undefined) {
    try {
      const list = await accountApi<{ users: Array<{ id: number; name: string }> }>("/users");
      const me = list.users.find((u) => u.name === session.name);
      if (me) {
        await accountApi(`/users/${me.id}/sign-out-everywhere`, {
          method: "POST",
          actor: session.name,
        });
      }
    } catch {
      // Best effort: still drop this browser's cookie below.
    }
  }
  await clearSessionCookie();
  redirect("/login");
}

export async function claimAccountAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const session = await requireSession();
  if (session.sv !== undefined) return { error: "This account is already in the database." };
  const email = String(formData.get("email") || "").trim().toLowerCase();
  const password = String(formData.get("password") || "");
  const confirm = String(formData.get("confirm") || "");
  if (!email) return { error: "Enter an email address for password resets." };
  if (password !== confirm) return { error: "The two passwords do not match." };
  if (password.length < 12) return { error: "Use at least 12 characters." };
  try {
    const res = await accountApi<EngineUserResponse>("/claim", {
      json: { name: session.name, email, password, role: session.role },
      actor: session.name,
    });
    await setSessionCookie(toSessionUser(res.user));
  } catch (e) {
    return failure(e);
  }
  redirect("/account");
}

/* ── owner-only user management ─────────────────────────────────────────── */

async function ownerActor(): Promise<string> {
  await requireRole("owner", "/users");
  return (await requireSession()).name;
}

export async function inviteUserAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const actor = await ownerActor();
  const name = String(formData.get("name") || "").trim().toLowerCase();
  const email = String(formData.get("email") || "").trim().toLowerCase();
  const role = String(formData.get("role") || "client");
  if (!name) return { error: "Enter a user name." };
  if (!email) return { error: "Enter an email address." };
  const meta = await requestMeta();
  try {
    const res = await accountApi<{ ok: boolean; invite_url: string; mail_sent: boolean }>(
      "/users/invite",
      { json: { name, email, role, base_url: meta.baseUrl }, actor },
    );
    revalidatePath("/users");
    if (res.mail_sent) {
      return { ok: true, message: `Invitation sent to ${email}.`, mailSent: true };
    }
    return {
      ok: true,
      message: "User created. Email is not configured, so copy the one-time invite link below.",
      inviteUrl: res.invite_url || undefined,
      mailSent: false,
    };
  } catch (e) {
    return failure(e);
  }
}

export async function updateUserAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const actor = await ownerActor();
  const id = Number(formData.get("id"));
  if (!Number.isInteger(id) || id <= 0) return { error: "Unknown user." };
  const payload: { role?: string; disabled?: boolean } = {};
  const role = formData.get("role");
  if (typeof role === "string" && role) payload.role = role;
  const disabled = formData.get("disabled");
  if (typeof disabled === "string" && disabled) payload.disabled = disabled === "true";
  if (payload.role === undefined && payload.disabled === undefined) return { error: "Nothing to update." };
  try {
    await accountApi(`/users/${id}`, { method: "PATCH", json: payload, actor });
    revalidatePath("/users");
    return { ok: true, message: "User updated." };
  } catch (e) {
    return failure(e);
  }
}

export async function deleteUserAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const actor = await ownerActor();
  const id = Number(formData.get("id"));
  if (!Number.isInteger(id) || id <= 0) return { error: "Unknown user." };
  const name = String(formData.get("name") || "").trim().toLowerCase();
  if (name && name === actor) return { error: "You cannot delete your own account from here." };
  try {
    await accountApi(`/users/${id}`, { method: "DELETE", actor });
    revalidatePath("/users");
    return { ok: true, message: "User deleted." };
  } catch (e) {
    return failure(e);
  }
}

export async function userResetLinkAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const actor = await ownerActor();
  const id = Number(formData.get("id"));
  if (!Number.isInteger(id) || id <= 0) return { error: "Unknown user." };
  const meta = await requestMeta();
  try {
    const res = await accountApi<{ ok: boolean; url: string }>(`/users/${id}/reset-link`, {
      json: { base_url: meta.baseUrl },
      actor,
    });
    return { ok: true, inviteUrl: res.url, message: "One-time reset link created (valid for 30 minutes)." };
  } catch (e) {
    return failure(e);
  }
}

export async function userSignOutAction(
  _prev: ActionResult | null,
  formData: FormData,
): Promise<ActionResult> {
  const actor = await ownerActor();
  const id = Number(formData.get("id"));
  if (!Number.isInteger(id) || id <= 0) return { error: "Unknown user." };
  try {
    await accountApi(`/users/${id}/sign-out-everywhere`, { method: "POST", actor });
    revalidatePath("/users");
    return { ok: true, message: "Signed out everywhere." };
  } catch (e) {
    return failure(e);
  }
}
