import Link from "next/link";
import { AccountApiError, accountApi } from "@/lib/account-api";
import { requireRole } from "@/lib/guard";
import { requireSession } from "@/lib/session";
import type { EngineAccount } from "@/lib/users";
import { UsersManager, type LoginEventView } from "./users-manager";

export const dynamic = "force-dynamic";

interface UsersResponse {
  users: EngineAccount[];
  mail_configured: boolean;
  public_url: string;
}

export default async function UsersPage() {
  await requireRole("owner", "/");
  const me = await requireSession();

  try {
    const [data, logins] = await Promise.all([
      accountApi<UsersResponse>("/users"),
      accountApi<{ events: LoginEventView[] }>("/logins?limit=50"),
    ]);
    return (
      <UsersManager
        users={data.users}
        mailConfigured={data.mail_configured}
        logins={logins.events}
        me={me.name}
      />
    );
  } catch (e) {
    const message = e instanceof AccountApiError ? e.message : "The account service could not be reached.";
    return (
      <div className="mx-auto max-w-lg rounded-2xl border border-line bg-card p-8 text-center">
        <h1 className="text-lg font-semibold text-ink">Users are unavailable</h1>
        <p className="mt-2 text-sm text-ink-faint">{message}</p>
        <Link
          href="/users"
          className="mt-5 inline-flex rounded-md bg-accent-strong px-4 py-2 text-sm font-medium text-page transition-colors hover:bg-accent"
        >
          Try again
        </Link>
      </div>
    );
  }
}
