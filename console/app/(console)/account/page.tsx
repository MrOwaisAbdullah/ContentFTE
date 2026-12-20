import { accountApi } from "@/lib/account-api";
import { requireSession } from "@/lib/session";
import { ChangeEmailForm, ChangePasswordForm, ClaimForm, SignOutEverywhere } from "./account-forms";

export const dynamic = "force-dynamic";

export default async function AccountPage() {
  const user = await requireSession();
  const isDatabaseAccount = user.sv !== undefined;
  let email = "";
  if (isDatabaseAccount) {
    try {
      const state = await accountApi<{ exists: boolean; email?: string }>(
        `/session?name=${encodeURIComponent(user.name)}`,
        { timeoutMs: 4_000 },
      );
      email = state.email || "";
    } catch {
      // The page still renders; the forms will report an engine error on submit.
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight text-ink">Account</h1>
        <p className="mt-1 text-sm text-ink-faint">
          Signed in as <span className="font-mono text-ink">{user.name}</span> · {user.role}
          {isDatabaseAccount ? " · database account" : " · environment account"}
        </p>
      </header>

      {isDatabaseAccount ? (
        <>
          <ChangePasswordForm />
          <ChangeEmailForm email={email} />
          <SignOutEverywhere />
        </>
      ) : (
        <ClaimForm name={user.name} role={user.role} />
      )}
    </div>
  );
}
