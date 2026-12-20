"use client";

import { useActionState, useEffect, useState } from "react";
import {
  changeEmailAction,
  changePasswordAction,
  claimAccountAction,
  signOutEverywhereAction,
  type ActionResult,
} from "@/actions/account";
import { PasswordField, PasswordStrengthMeter } from "@/components/password-field";
import { PendingButton } from "@/lib/interactive";
import { CheckCircle2, KeyRound, Mail, ShieldAlert } from "lucide-react";

const inputClass =
  "touch-h w-full rounded-md border border-line bg-page px-3 py-2.5 text-sm outline-none focus:border-accent";
const buttonClass =
  "touch-h inline-flex items-center justify-center gap-2 rounded-md bg-accent-strong px-4 py-2.5 text-sm font-medium text-page transition-colors hover:bg-accent disabled:cursor-not-allowed disabled:opacity-50";
const cardClass = "rounded-2xl border border-line bg-card p-4 space-y-4 sm:p-6";

function ResultNote({ state }: { state: ActionResult | null }) {
  if (!state?.error && !state?.message) return null;
  if (state.error) {
    return (
      <p className="rounded-md border border-rose-400/30 bg-rose-400/10 px-3 py-2 text-xs text-rose-300" role="alert">
        {state.error}
      </p>
    );
  }
  return (
    <p className="flex items-center gap-2 rounded-md border border-tertiary/30 bg-tertiary/10 px-3 py-2 text-xs text-tertiary" role="status">
      <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden /> {state.message}
    </p>
  );
}

export function ChangePasswordForm() {
  const [state, formAction, pending] = useActionState(changePasswordAction, null);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [current, setCurrent] = useState("");

  useEffect(() => {
    if (state?.ok) {
      setCurrent("");
      setPassword("");
      setConfirm("");
    }
  }, [state]);

  return (
    <section className={cardClass}>
      <div className="flex items-center gap-2">
        <KeyRound className="h-4 w-4 text-accent" aria-hidden />
        <h2 className="text-sm font-semibold text-ink">Change password</h2>
      </div>
      <p className="text-xs text-ink-faint">
        Changing your password signs out every other session and emails a notice if an email is on file.
      </p>
      <form action={formAction} className="space-y-4">
        <div>
          <label htmlFor="account-current-password" className="mb-1.5 block text-xs text-ink-faint">
            Current password
          </label>
          <PasswordField
            id="account-current-password"
            name="current_password"
            ariaLabel="Current password"
            autoComplete="current-password"
            required
            onValueChange={setCurrent}
          />
        </div>
        <div>
          <label htmlFor="account-new-password" className="mb-1.5 block text-xs text-ink-faint">
            New password
          </label>
          <PasswordField
            id="account-new-password"
            name="password"
            ariaLabel="New password"
            autoComplete="new-password"
            required
            minLength={12}
            onValueChange={setPassword}
          />
          <PasswordStrengthMeter password={password} />
        </div>
        <div>
          <label htmlFor="account-confirm-password" className="mb-1.5 block text-xs text-ink-faint">
            Confirm new password
          </label>
          <PasswordField
            id="account-confirm-password"
            name="confirm"
            ariaLabel="Confirm new password"
            autoComplete="new-password"
            required
            minLength={12}
            onValueChange={setConfirm}
          />
        </div>
        <ResultNote state={state} />
        <button type="submit" disabled={pending || !current || !password || !confirm} className={buttonClass}>
          {pending ? "Saving…" : "Change password"}
        </button>
      </form>
    </section>
  );
}

export function ChangeEmailForm({ email }: { email: string }) {
  const [state, formAction, pending] = useActionState(changeEmailAction, null);
  return (
    <section className={cardClass}>
      <div className="flex items-center gap-2">
        <Mail className="h-4 w-4 text-accent" aria-hidden />
        <h2 className="text-sm font-semibold text-ink">Reset email</h2>
      </div>
      <p className="text-xs text-ink-faint">
        Used for password reset links. Changing it signs out other sessions.
      </p>
      <form action={formAction} className="space-y-4">
        <div>
          <label htmlFor="account-email" className="mb-1.5 block text-xs text-ink-faint">
            Email address
          </label>
          <input
            id="account-email"
            name="email"
            type="email"
            autoComplete="email"
            required
            defaultValue={email}
            className={inputClass}
          />
        </div>
        <ResultNote state={state} />
        <button type="submit" disabled={pending} className={buttonClass}>
          {pending ? "Saving…" : "Save email"}
        </button>
      </form>
    </section>
  );
}

export function SignOutEverywhere() {
  return (
    <section className={cardClass}>
      <div className="flex items-center gap-2">
        <ShieldAlert className="h-4 w-4 text-gold" aria-hidden />
        <h2 className="text-sm font-semibold text-ink">Sign out everywhere</h2>
      </div>
      <p className="text-xs text-ink-faint">
        Ends every session for this account, including this browser. You will need to sign in again.
      </p>
      <form action={signOutEverywhereAction}>
        <PendingButton
          confirmMessage="End every session for your account and sign out of this browser?"
          confirmTitle="Sign out everywhere?"
          confirmButtonLabel="Sign out everywhere"
          confirmVariant="danger"
          pendingLabel="Signing out…"
          className="touch-h inline-flex items-center justify-center rounded-md border border-gold/40 bg-gold/10 px-4 py-2.5 text-sm font-medium text-gold transition-colors hover:bg-gold/20 disabled:opacity-50"
        >
          Sign out everywhere
        </PendingButton>
      </form>
    </section>
  );
}

export function ClaimForm({ name, role }: { name: string; role: string }) {
  const [state, formAction, pending] = useActionState(claimAccountAction, null);
  const [password, setPassword] = useState("");
  return (
    <section className={cardClass}>
      <h2 className="text-sm font-semibold text-ink">Move this account to the database</h2>
      <p className="text-xs text-ink-faint">
        <strong className="font-mono text-ink">{name}</strong> ({role}) currently signs in from environment
        variables. Add an email and a real password to enable password resets, the Users page and session
        revocation. After this, this user name is decided by the database only.
      </p>
      <form action={formAction} className="space-y-4">
        <div>
          <label htmlFor="claim-email" className="mb-1.5 block text-xs text-ink-faint">
            Email address
          </label>
          <input
            id="claim-email"
            name="email"
            type="email"
            autoComplete="email"
            required
            className={inputClass}
          />
        </div>
        <div>
          <label htmlFor="claim-password" className="mb-1.5 block text-xs text-ink-faint">
            New password
          </label>
          <PasswordField
            id="claim-password"
            name="password"
            ariaLabel="New password"
            autoComplete="new-password"
            required
            minLength={12}
            onValueChange={setPassword}
          />
          <PasswordStrengthMeter password={password} />
        </div>
        <div>
          <label htmlFor="claim-confirm" className="mb-1.5 block text-xs text-ink-faint">
            Confirm password
          </label>
          <PasswordField
            id="claim-confirm"
            name="confirm"
            ariaLabel="Confirm password"
            autoComplete="new-password"
            required
            minLength={12}
          />
        </div>
        <ResultNote state={state} />
        <button type="submit" disabled={pending || !password} className={buttonClass}>
          {pending ? "Moving…" : "Move account to database"}
        </button>
      </form>
    </section>
  );
}
