"use client";

// Keys for an outside assistant (Claude, ChatGPT, ...). One key can sign in several apps; revoking it ends them all.
import { useActionState } from "react";
import { createAssistantKeyAction, revokeAssistantKeyAction, type AssistantKeyResult } from "@/actions/instances";
import { CopyText } from "@/components/copy-text";
import { AssistantGuide, HowTo } from "@/components/guides";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { AssistantKeysView } from "@/lib/engine";
import { fmtDateTimeUtc } from "@/lib/format";
import { PendingButton } from "@/lib/interactive";
import { BTN_GHOST, BTN_PRIMARY } from "@/lib/ui";

const FIELD = "touch-h w-full rounded-lg border border-line bg-card px-3 py-2 text-base text-ink focus:border-accent focus:outline-none sm:text-sm";
const LABEL = "block text-xs font-semibold text-ink";

export function AssistantsCard({
  view,
  sites,
  canEdit,
}: {
  view: AssistantKeysView;
  sites: { slug: string; name: string }[];
  canEdit: boolean;
}) {
  const [made, create] = useActionState<AssistantKeyResult, FormData>(createAssistantKeyAction, {});
  const keys = view.keys.filter((k) => k.active);
  const nameOf = (slug: string | null) => sites.find((s) => s.slug === slug)?.name ?? slug ?? "";
  return (
    <Card id="assistants">
      <CardHeader className="border-b border-line/50 pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-sm font-semibold">Connect an assistant</CardTitle>
          <Badge variant="outline" className="px-1.5 py-0 text-[10px]">
            {keys.length ? `${keys.length} ${keys.length === 1 ? "key" : "keys"}` : "Not connected"}
          </Badge>
        </div>
        <CardDescription className="text-xs">
          Optional. Claude, ChatGPT, Gemini, Grok or Muse can research topics, judge drafts and correct them. They can&apos;t approve
          or publish.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5 pt-5">
        {view.address ? (
          <div className="space-y-1.5">
            <p className="text-xs font-semibold text-ink">Address for your app</p>
            <p className="break-all rounded-lg border border-line bg-page px-3 py-2 font-mono text-xs text-ink">{view.address}</p>
            <CopyText text={view.address} label="Copy the address" />
          </div>
        ) : null}
        <HowTo title="How to connect" open={!keys.length}>
          <AssistantGuide here={view} />
        </HowTo>

        {keys.length ? (
          <ul className="divide-y divide-line/60 rounded-xl border border-line">
            {keys.map((k) => (
              <li key={k.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                <div className="min-w-0 space-y-0.5 text-sm">
                  <p className="break-words font-medium text-ink">
                    {k.label} <span className="font-mono text-xs font-normal text-ink-dim">{k.prefix}…</span>
                  </p>
                  <p className="break-words text-xs leading-5 text-ink-dim">
                    {k.all_sites ? "All sites" : nameOf(k.site)}
                    {k.apps.length ? `. Signed in: ${k.apps.join(", ")}` : ""}.{" "}
                    {k.last_used_at ? `Last used ${fmtDateTimeUtc(k.last_used_at)}.` : "Not used yet."}
                  </p>
                </div>
                {canEdit ? (
                  <form action={revokeAssistantKeyAction}>
                    <input type="hidden" name="key_id" value={k.id} />
                    <PendingButton
                      pendingLabel="Revoking…"
                      confirmTitle="Revoke this key?"
                      confirmMessage={`${k.label} stops working at once${k.apps.length ? `, and ${k.apps.join(", ")} will be signed out` : ""}.`}
                      confirmButtonLabel="Revoke key"
                      confirmVariant="danger"
                      className={`${BTN_GHOST} touch-h`}
                    >
                      Revoke
                    </PendingButton>
                  </form>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}

        {canEdit ? (
          <form action={create} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label htmlFor="assistant-label" className={LABEL}>
                  Name for the key
                </label>
                <input id="assistant-label" name="label" required maxLength={60} placeholder="Claude on my laptop" className={FIELD} />
              </div>
              <div className="space-y-1.5">
                <label htmlFor="assistant-site" className={LABEL}>
                  Works for
                </label>
                <select id="assistant-site" name="site_slug" defaultValue="" className={FIELD}>
                  <option value="">All sites</option>
                  {sites.map((s) => (
                    <option key={s.slug} value={s.slug}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {made.err ? (
              <p role="alert" className="text-sm text-rose-700 dark:text-rose-300">
                {made.err}
              </p>
            ) : null}
            <PendingButton pendingLabel="Creating…" className={`touch-h ${BTN_PRIMARY} justify-center`}>
              Create key
            </PendingButton>
          </form>
        ) : null}
        {made.key ? (
          <div role="status" className="space-y-2 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4">
            <p className="text-sm font-semibold text-amber-800 dark:text-amber-300">Copy this key now. You can&apos;t see it again.</p>
            <p className="select-all break-all rounded-lg border border-line bg-page px-3 py-2 font-mono text-xs text-ink">{made.key}</p>
            <CopyText text={made.key} label="Copy the key" />
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
