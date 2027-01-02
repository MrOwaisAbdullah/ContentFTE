"use client";

import { saveEngineSettingsAction } from "@/actions/instances";
import type { PlatformSettingsView } from "@/lib/engine";
import { JUDGE_MODELS, SECRET_SETTINGS, TEXT_SETTINGS, type SettingField } from "@/lib/engine-presets";
import { PendingButton } from "@/lib/interactive";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Save } from "lucide-react";

const input =
  "touch-h w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent";

function Source({ source }: { source: "console" | "environment" | "unset" }) {
  if (source === "console") return <Badge variant="outline" className="text-[10px] border-emerald-500/40 text-emerald-500 py-0 px-1.5">Saved here</Badge>;
  if (source === "environment") return <Badge variant="outline" className="text-[10px] py-0 px-1.5">Set by your host</Badge>;
  return <Badge variant="outline" className="text-[10px] py-0 px-1.5 text-ink-faint">Not set</Badge>;
}

/** The keys every site uses. A site with its own key for a service uses that one instead. */
export function SharedServicesForm({ view, canEdit }: { view: PlatformSettingsView; canEdit: boolean }) {
  const f = view.fields;

  const secretField = (s: SettingField) => {
    const st = f[s.name];
    return (
      <div key={s.name} className="space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <label htmlFor={s.name} className="text-xs font-semibold text-ink">{s.label}</label>
          <Source source={st?.source ?? "unset"} />
        </div>
        <input
          id={s.name}
          name={s.name}
          type="password"
          autoComplete="off"
          disabled={!canEdit}
          placeholder={
            st?.source === "console"
              ? "•••••••• saved. Leave blank to keep"
              : st?.source === "environment"
                ? "Set by your host. Type to replace it"
                : "Paste the key"
          }
          className={input}
        />
        <p className="text-[11px] text-ink-faint">{s.hint}</p>
        {st?.source === "console" ? (
          <label className="flex items-center gap-1.5 text-[11px] text-ink-faint cursor-pointer">
            <input type="checkbox" name="clear_setting" value={s.name} className="h-3 w-3 accent-accent rounded" />
            <span>Remove the saved {s.label.toLowerCase()} when I save</span>
          </label>
        ) : null}
      </div>
    );
  };

  const textField = (s: SettingField) => (
    <div key={s.name} className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={s.name} className="text-xs font-semibold text-ink">{s.label}</label>
        <Source source={f[s.name]?.source ?? "unset"} />
      </div>
      <input id={s.name} name={s.name} type="text" defaultValue={f[s.name]?.value ?? ""} disabled={!canEdit} className={input} />
      <p className="text-[11px] text-ink-faint">{s.hint}</p>
    </div>
  );

  return (
    <form action={saveEngineSettingsAction}>
      <Card>
        <CardHeader className="pb-3 border-b border-line/50">
          <CardTitle className="text-sm font-semibold">Shared keys</CardTitle>
          <CardDescription className="text-xs">
            Used by every site. To give one site its own key, open Sites, the site, then AI key: its key is used instead. Each key is tried before it is saved, stored encrypted and never shown again.
          </CardDescription>
        </CardHeader>
        <CardContent className="pt-5 space-y-5">
          <div className="grid gap-5 md:grid-cols-2">
            {SECRET_SETTINGS.map(secretField)}
            {TEXT_SETTINGS.map(textField)}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="GEMINI_USE_ROUTER" className="text-xs font-semibold text-ink">Router for the Gemini key</label>
                <Source source={f.GEMINI_USE_ROUTER?.source ?? "unset"} />
              </div>
              <select id="GEMINI_USE_ROUTER" name="GEMINI_USE_ROUTER" defaultValue={f.GEMINI_USE_ROUTER?.value === "on" ? "on" : "off"} disabled={!canEdit} className={input}>
                <option value="off">Off: call Google directly (paid keys)</option>
                <option value="on">On: pace a free key so it stays within its limits</option>
              </select>
              <p className="text-[11px] text-ink-faint">A site with its own key chooses this for itself.</p>
            </div>
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <label htmlFor="JUDGE_MODEL" className="text-xs font-semibold text-ink">Reviewer model</label>
                <Source source={f.JUDGE_MODEL?.source ?? "unset"} />
              </div>
              <select id="JUDGE_MODEL" name="JUDGE_MODEL" defaultValue={f.JUDGE_MODEL?.value === "deepseek-v4-flash" ? "" : (f.JUDGE_MODEL?.value ?? "")} disabled={!canEdit} className={input}>
                {JUDGE_MODELS.map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
              <p className="text-[11px] text-ink-faint">Reads every new draft and scores it before you do. If this model is busy, another one is used.</p>
            </div>
          </div>
          {canEdit ? (
            <div className="flex justify-end">
              <PendingButton
                pendingLabel="Saving…"
                className="touch-h inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-accent text-white font-mono text-xs font-semibold shadow-xs hover:brightness-110 transition-all cursor-pointer"
                leftIcon={<Save className="h-3.5 w-3.5" />}
              >
                Save shared keys
              </PendingButton>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </form>
  );
}
