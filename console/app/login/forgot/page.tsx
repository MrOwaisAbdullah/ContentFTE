"use client";

import { useActionState } from "react";
import Link from "next/link";
import { forgotAction } from "@/actions/account";
import { Bot } from "lucide-react";

export default function ForgotPasswordPage() {
  const [state, formAction, pending] = useActionState(forgotAction, null);

  return (
    <main className="mx-auto mt-24 max-w-sm rounded-2xl border border-line bg-card p-8 shadow-lg shadow-black/40">
      <div className="mb-6 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent/10 text-accent" aria-hidden>
          <Bot className="h-5 w-5" />
        </span>
        <div>
          <h1 className="text-lg font-semibold text-ink">Reset your password</h1>
          <p className="text-xs text-ink-faint">
            Enter your user name or the email on your account. We&apos;ll send a one-time reset link.
          </p>
        </div>
      </div>
      {state?.ok ? (
        <div className="space-y-4">
          <p className="rounded-md border border-tertiary/30 bg-tertiary/10 px-3 py-2.5 text-xs text-tertiary" role="status">
            {state.message}
          </p>
          <Link
            href="/login"
            className="block w-full rounded-md border border-line px-3 py-2.5 text-center text-sm font-medium text-ink transition-colors hover:bg-surface-container"
          >
            Back to sign in
          </Link>
        </div>
      ) : (
        <form action={formAction} className="space-y-4">
          <div>
            <label htmlFor="forgot-identifier" className="mb-1.5 block text-xs text-ink-faint">
              User name or email
            </label>
            <input
              id="forgot-identifier"
              type="text"
              name="identifier"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              required
              autoFocus
              className="w-full rounded-md border border-line bg-page px-3 py-2.5 text-sm outline-none focus:border-accent"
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
            {pending ? "Sending…" : "Send reset link"}
          </button>
          <Link href="/login" className="block text-center text-xs text-ink-faint hover:text-ink">
            Back to sign in
          </Link>
        </form>
      )}
    </main>
  );
}
