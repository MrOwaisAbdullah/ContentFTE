"use client";

import { useActionState, useState } from "react";
import Link from "next/link";
import {
  deleteUserAction,
  inviteUserAction,
  updateUserAction,
  userResetLinkAction,
  userSignOutAction,
  type ActionResult,
} from "@/actions/account";
import { PendingButton } from "@/lib/interactive";
import type { EngineAccount } from "@/lib/users";
import { Check, Copy, UserPlus, Users } from "lucide-react";

export interface LoginEventView {
  id: number;
  name: string;
  ok: boolean;
  ip: string;
  user_agent: string;
  reason: string;
  at: string | null;
}

const inputClass =
  "touch-h w-full rounded-md border border-line bg-page px-3 py-2 text-sm outline-none focus:border-accent";
const smallButton =
  "touch-h inline-flex items-center justify-center gap-1.5 rounded-md border border-line bg-surface-container px-2.5 py-1.5 text-xs font-medium text-ink transition-colors hover:bg-surface-container-high disabled:cursor-not-allowed disabled:opacity-50";

function CopyLink({ url, label = "One-time link" }: { url: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }
  return (
    <div className="mt-2 flex items-center gap-2">
      <input
        readOnly
        value={url}
        aria-label={label}
        onFocus={(e) => e.currentTarget.select()}
        className="touch-h min-w-0 flex-1 rounded-md border border-line bg-page px-2 py-1.5 font-mono text-[11px] text-ink"
      />
      <button type="button" onClick={copy} className={smallButton} aria-label="Copy link">
        {copied ? <Check className="h-3.5 w-3.5" aria-hidden /> : <Copy className="h-3.5 w-3.5" aria-hidden />}
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

function ActionNote({ state }: { state: ActionResult | null }) {
  if (!state?.error && !state?.message) return null;
  return (
    <p
      className={`mt-2 text-[11px] ${state.error ? "text-rose-300" : "text-tertiary"}`}
      role={state.error ? "alert" : "status"}
    >
      {state.error || state.message}
    </p>
  );
}

function InviteForm() {
  const [state, formAction, pending] = useActionState(inviteUserAction, null);
  return (
    <section className="rounded-2xl border border-line bg-card p-4 sm:p-6">
      <div className="mb-4 flex items-center gap-2">
        <UserPlus className="h-4 w-4 text-accent" aria-hidden />
        <h2 className="text-sm font-semibold text-ink">Invite a user</h2>
      </div>
      <form action={formAction} className="grid gap-3 sm:grid-cols-4">
        <div>
          <label htmlFor="invite-name" className="mb-1 block text-xs text-ink-faint">
            User name
          </label>
          <input id="invite-name" name="name" required autoComplete="off" spellCheck={false} className={inputClass} />
        </div>
        <div>
          <label htmlFor="invite-email" className="mb-1 block text-xs text-ink-faint">
            Email
          </label>
          <input id="invite-email" name="email" type="email" required autoComplete="off" className={inputClass} />
        </div>
        <div>
          <label htmlFor="invite-role" className="mb-1 block text-xs text-ink-faint">
            Role
          </label>
          <select id="invite-role" name="role" defaultValue="client" className={inputClass}>
            <option value="client">client (read-only)</option>
            <option value="reviewer">reviewer (content work)</option>
            <option value="owner">owner (everything)</option>
          </select>
        </div>
        <div className="flex items-end">
          <button
            type="submit"
            disabled={pending}
            className="touch-h w-full rounded-md bg-accent-strong px-4 py-2 text-sm font-medium text-page transition-colors hover:bg-accent disabled:cursor-not-allowed disabled:opacity-50"
          >
            {pending ? "Inviting…" : "Create invite"}
          </button>
        </div>
      </form>
      <ActionNote state={state} />
      {state?.inviteUrl ? <CopyLink url={state.inviteUrl} label="Invite link" /> : null}
    </section>
  );
}

function UserRow({
  user,
  isSelf,
  mailConfigured,
}: {
  user: EngineAccount;
  isSelf: boolean;
  mailConfigured: boolean;
}) {
  const [updateState, updateAction, updating] = useActionState(updateUserAction, null);
  const [resetState, resetAction, resetting] = useActionState(userResetLinkAction, null);
  const [signOutState, signOutAction, signingOut] = useActionState(userSignOutAction, null);
  const [deleteState, deleteAction, deleting] = useActionState(deleteUserAction, null);
  const note = updateState?.error || updateState?.message ? updateState : resetState?.error || resetState?.message ? resetState : signOutState?.error || signOutState?.message ? signOutState : deleteState;

  return (
    <div className={`rounded-xl border p-4 ${user.disabled ? "border-line bg-surface-container/40 opacity-75" : "border-line bg-card"}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm font-semibold text-ink">{user.name}</span>
            {isSelf ? (
              <span className="rounded bg-primary-container/15 px-1.5 py-0.5 text-[10px] font-semibold text-primary-container">
                you
              </span>
            ) : null}
            {user.disabled ? (
              <span className="rounded bg-rose-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-rose-300">
                disabled
              </span>
            ) : null}
            {user.has_password === false && !user.disabled && user.last_login_at === null ? (
              <span className="rounded bg-gold/15 px-1.5 py-0.5 text-[10px] font-semibold text-gold">
                invite pending
              </span>
            ) : null}
          </div>
          <p className="mt-1 break-all text-xs text-ink-faint">{user.email || "No email on file"}</p>
          <p className="mt-1 text-[11px] text-ink-faint">
            Last sign-in: {user.last_login_at ? new Date(user.last_login_at).toLocaleString() : "never"}
          </p>
        </div>
        <form action={updateAction} className="flex flex-wrap items-end gap-2">
          <input type="hidden" name="id" value={user.id} />
          <div>
            <label htmlFor={`role-${user.id}`} className="mb-1 block text-[11px] text-ink-faint">
              Role
            </label>
            <select
              id={`role-${user.id}`}
              name="role"
              defaultValue={user.role}
              className="touch-h rounded-md border border-line bg-page px-2 py-1.5 text-xs outline-none focus:border-accent"
            >
              <option value="client">client</option>
              <option value="reviewer">reviewer</option>
              <option value="owner">owner</option>
            </select>
          </div>
          <button type="submit" disabled={updating} className={smallButton}>
            {updating ? "Saving…" : "Save role"}
          </button>
        </form>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
        <form action={updateAction}>
          <input type="hidden" name="id" value={user.id} />
          <input type="hidden" name="disabled" value={user.disabled ? "false" : "true"} />
          <button type="submit" disabled={updating} className={smallButton}>
            {updating ? "Saving…" : user.disabled ? "Enable user" : "Disable user"}
          </button>
        </form>

        <form action={resetAction}>
          <input type="hidden" name="id" value={user.id} />
          <button type="submit" disabled={resetting || user.disabled} className={smallButton}>
            {resetting ? "Creating…" : "Create reset link"}
          </button>
        </form>

        <form action={signOutAction}>
          <input type="hidden" name="id" value={user.id} />
          <button type="submit" disabled={signingOut || user.disabled} className={smallButton}>
            {signingOut ? "Signing out…" : "Sign out everywhere"}
          </button>
        </form>

        {!isSelf ? (
          <form action={deleteAction}>
            <input type="hidden" name="id" value={user.id} />
            <input type="hidden" name="name" value={user.name} />
            <PendingButton
              confirmMessage={`Delete ${user.name}? Their sessions and sign-in history are removed too.`}
              confirmTitle="Delete user?"
              confirmButtonLabel="Delete user"
              confirmVariant="danger"
              pendingLabel="Deleting…"
              disabled={deleting}
              className="touch-h inline-flex items-center justify-center rounded-md border border-rose-400/40 bg-rose-400/10 px-2.5 py-1.5 text-xs font-medium text-rose-300 transition-colors hover:bg-rose-400/20 disabled:opacity-50"
            >
              Delete
            </PendingButton>
          </form>
        ) : null}

        {!mailConfigured ? (
          <span className="text-[11px] text-ink-faint">
            Email is not configured — use “Create reset link” and copy the one-time link.
          </span>
        ) : null}
      </div>
      {resetState?.inviteUrl ? <CopyLink url={resetState.inviteUrl} label={`Reset link for ${user.name}`} /> : null}
      <ActionNote state={note} />
    </div>
  );
}

export function UsersManager({
  users,
  mailConfigured,
  logins,
  me,
}: {
  users: EngineAccount[];
  mailConfigured: boolean;
  logins: LoginEventView[];
  me: string;
}) {
  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-ink">Users</h1>
        <p className="mt-1 text-sm text-ink-faint">
          Who can sign in. Only owners can add or remove people, and the last owner cannot be removed.
        </p>
      </header>

      {!mailConfigured ? (
        <p className="rounded-xl border border-gold/30 bg-gold/10 px-4 py-3 text-xs text-gold">
          Email is not set up, so invites and password resets give you a one-time link to copy and send yourself.
          Whoever hosts ContentFTE can turn email on with <code>RESEND_API_KEY</code> and <code>MAIL_FROM</code>.
        </p>
      ) : null}

      <InviteForm />

      <section className="rounded-2xl border border-line bg-card p-4 sm:p-6">
        <div className="mb-4 flex items-center gap-2">
          <Users className="h-4 w-4 text-accent" aria-hidden />
          <h2 className="text-sm font-semibold text-ink">Accounts ({users.length})</h2>
        </div>
        {users.length === 0 ? (
          <div className="rounded-xl border border-dashed border-line p-6 text-center text-sm text-ink-faint">
            No database accounts yet. Invite someone above, or sign in with an environment account and move it to
            the database from{" "}
            <Link href="/account" className="text-accent hover:text-ink">
              Account
            </Link>
            .
          </div>
        ) : (
          <div className="space-y-3">
            {users.map((u) => (
              <UserRow key={u.id} user={u} isSelf={u.name === me} mailConfigured={mailConfigured} />
            ))}
          </div>
        )}
      </section>

      <section className="rounded-2xl border border-line bg-card p-4 sm:p-6">
        <h2 className="mb-1 text-sm font-semibold text-ink">Recent sign-ins</h2>
        <p className="mb-4 text-xs text-ink-faint">Latest 50 attempts (successful and failed), recorded by the engine.</p>
        {logins.length === 0 ? (
          <p className="text-sm text-ink-faint">No sign-in attempts recorded yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead className="text-[11px] uppercase tracking-wide text-ink-faint">
                <tr>
                  <th className="pb-2 pr-4">When</th>
                  <th className="pb-2 pr-4">User</th>
                  <th className="pb-2 pr-4">Result</th>
                  <th className="pb-2 pr-4">IP</th>
                  <th className="pb-2">Client</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {logins.map((event) => (
                  <tr key={event.id}>
                    <td className="whitespace-nowrap py-2 pr-4 text-ink-faint">
                      {event.at ? new Date(event.at).toLocaleString() : "—"}
                    </td>
                    <td className="py-2 pr-4 font-mono text-ink">{event.name || "—"}</td>
                    <td className="py-2 pr-4">
                      <span className={event.ok ? "text-tertiary" : "text-rose-300"}>
                        {event.ok ? "ok" : `failed${event.reason ? ` (${event.reason})` : ""}`}
                      </span>
                    </td>
                    <td className="whitespace-nowrap py-2 pr-4 font-mono text-ink-faint">{event.ip || "—"}</td>
                    <td className="max-w-[220px] truncate py-2 text-ink-faint" title={event.user_agent}>
                      {event.user_agent || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
