"use client";

// The Google login that lets the console read Search Console. One service account serves every site.
import { saveEngineSettingsAction } from "@/actions/instances";
import { CopyText } from "@/components/copy-text";
import { HowTo, SearchConsoleGuide } from "@/components/guides";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PendingButton } from "@/lib/interactive";
import { BTN_PRIMARY } from "@/lib/ui";

export function SearchConsoleForm({
  source,
  email,
  canEdit,
}: {
  source: "console" | "environment" | "unset";
  /** The service account's address, "" until a login is saved. */
  email: string;
  canEdit: boolean;
}) {
  const saved = source !== "unset" || Boolean(email);
  return (
    <form action={saveEngineSettingsAction}>
      <Card id="search-console">
        <CardHeader className="border-b border-line/50 pb-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="text-sm font-semibold">Google Search Console</CardTitle>
            <Badge variant="outline" className="px-1.5 py-0 text-[10px]">
              {source === "console" ? "Saved here" : saved ? "Set by your host" : "Not set"}
            </Badge>
          </div>
          <CardDescription className="text-xs">
            Optional. Shows clicks and search positions for your sites. Set it up once for all of them.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 pt-5">
          {email ? (
            <div className="space-y-1.5 text-xs text-ink-dim">
              <p>Add this address as a user on each site in Search Console:</p>
              <p className="break-all rounded-lg border border-line bg-page px-3 py-2 font-mono text-ink">{email}</p>
              <CopyText text={email} label="Copy the address" />
            </div>
          ) : null}
          <HowTo title="How to get the Google key file" open={!saved}>
            <SearchConsoleGuide />
          </HowTo>
          <div className="space-y-1.5">
            <label htmlFor="SEARCH_CONSOLE_CREDENTIALS" className="block text-xs font-semibold text-ink">
              Google key file (paste the whole .json)
            </label>
            <textarea
              id="SEARCH_CONSOLE_CREDENTIALS"
              name="SEARCH_CONSOLE_CREDENTIALS"
              rows={4}
              autoComplete="off"
              spellCheck={false}
              disabled={!canEdit}
              placeholder={saved ? "A key file is saved. Leave empty to keep it" : '{ "type": "service_account", … }'}
              className="w-full rounded-lg border border-line bg-card px-3 py-2 font-mono text-xs text-ink focus:border-accent focus:outline-none"
            />
          </div>
          {source === "console" ? (
            <label className="flex cursor-pointer items-center gap-1.5 text-[11px] text-ink-faint">
              <input type="checkbox" name="clear_setting" value="SEARCH_CONSOLE_CREDENTIALS" className="h-3 w-3 rounded accent-accent" />
              <span>Remove the saved key file when I save</span>
            </label>
          ) : null}
          {canEdit ? (
            <div className="flex justify-end">
              <PendingButton pendingLabel="Checking with Google…" className={`touch-h ${BTN_PRIMARY} justify-center`}>
                Save Google key
              </PendingButton>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </form>
  );
}
