"use client";

import { Suspense, useActionState, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { resetAction } from "@/actions/account";
import { PasswordField, PasswordStrengthMeter } from "@/components/password-field";
import { safePostResetPath } from "@/lib/safe-next";
import { Bot } from "lucide-react";

function ResetForm() {
  const sp = useSearchParams();
  const token = sp.get("token") || "";
  const next = safePostResetPath(sp.get("next"));
  const [state, formAction, pending] = useActionState(resetAction, null);
  const [password, setPassword] = useState("");

  return (
    <main className="mx-auto mt-24 max-w-sm rounded-2xl border border-line bg-card p-8 shadow-lg shadow-black/40">
      <div className="mb-6 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent/10 text-accent" aria-hidden>
          <Bot className="h-5 w-5" />
        </span>
        <div>
          <h1 className="text-lg font-semibold text-ink">Choose a new password</h1>
          <p className="text-xs text-ink-faint">
            Use at least 12 characters. Signing in again will sign out your other sessions.
          </p>
        </div>
      </div>
      {!token ? (
        <div className="space-y-4">
          <p className="rounded-md border border-rose-400/30 bg-rose-400/10 px-3 py-2 text-xs text-rose-300" role="alert">
            This reset link is missing its token. Request a new link.
          </p>
          <Link href="/login/forgot" className="block text-center text-xs text-accent hover:text-ink">
            Request a new reset link
          </Link>
        </div>
      ) : (
        <form action={formAction} className="space-y-4">
          <input type="hidden" name="token" value={token} />
          <input type="hidden" name="next" value={next} />
          <div>
            <label htmlFor="reset-password" className="mb-1.5 block text-xs text-ink-faint">
              New password
            </label>
            <PasswordField
              id="reset-password"
              name="password"
              ariaLabel="New password"
              autoComplete="new-password"
              required
              minLength={12}
              autoFocus
              onValueChange={setPassword}
            />
          </div>
          <PasswordStrengthMeter password={password} />
          <div>
            <label htmlFor="reset-confirm" className="mb-1.5 block text-xs text-ink-faint">
              Confirm password
            </label>
            <PasswordField
              id="reset-confirm"
              name="confirm"
              ariaLabel="Confirm password"
              autoComplete="new-password"
              required
              minLength={12}
            />
          </div>
          {state?.error ? (
            <p className="rounded-md border border-rose-400/30 bg-rose-400/10 px-3 py-2 text-xs text-rose-300" role="alert">
              {state.error}
            </p>
          ) : null}
          <button
            type="submit"
            disabled={pending}
            className="w-full rounded-md bg-accent-strong px-3 py-2.5 text-sm font-medium text-page transition-colors hover:bg-accent disabled:cursor-not-allowed disabled:opacity-50"
          >
            {pending ? "Saving…" : "Set password and sign in"}
          </button>
          <Link href="/login" className="block text-center text-xs text-ink-faint hover:text-ink">
            Back to sign in
          </Link>
        </form>
      )}
    </main>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense fallback={<main className="mx-auto mt-24 max-w-sm rounded-2xl border border-line bg-card p-8 shadow-lg shadow-black/40" />}>
      <ResetForm />
    </Suspense>
  );
}
