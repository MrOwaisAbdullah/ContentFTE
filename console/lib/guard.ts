import "server-only";
import { redirect } from "./flash-redirect";
import { currentInstance } from "./instances";
import { INSTANCE_FIELD, instanceMismatchMessage } from "./instance-guard";
import { requireSession } from "./session";
import { type Role, roleAllows } from "./users";

/**
 * Entry check for every mutating server action: a valid operator session AND the
 * form still targeting the instance the console is on (plan CON-03). Server
 * actions are public POST endpoints, so the session check can't be skipped.
 */
export async function requireOperator(formData: FormData, returnTo = "/", need: Role = "owner"): Promise<void> {
  const user = await requireSession();
  // CON-13: the role must be high enough for this action (lib/users.ts lists who can do what).
  if (!roleAllows(user.role, need)) {
    redirect(`${returnTo}?err=${encodeURIComponent(`${user.name} (${user.role}) cannot do this — it needs the ${need} role`)}`);
  }
  const current = await currentInstance();
  const problem = instanceMismatchMessage(String(formData.get(INSTANCE_FIELD) ?? ""), current.name);
  if (problem) redirect(`${returnTo}?err=${encodeURIComponent(problem)}`);
}

/** Session + role check for actions that carry no instance field (CON-13). */
export async function requireRole(need: Role, returnTo = "/"): Promise<void> {
  const user = await requireSession();
  if (!roleAllows(user.role, need)) {
    redirect(`${returnTo}?err=${encodeURIComponent(`${user.name} (${user.role}) cannot do this — it needs the ${need} role`)}`);
  }
}
