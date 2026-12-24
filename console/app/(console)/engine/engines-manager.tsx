"use client";

import Link from "next/link";
import { useState } from "react";
import { createEngineAction, deleteEngineAction, updateEngineAction } from "@/actions/instances";
import type { EngineProfile } from "@/lib/engine";
import {
  ENGINE_TYPES,
  ENGINE_TYPE_INFO,
  SECRET_SETTINGS,
  TEXT_SETTINGS,
  parseEngineType,
  type EngineType,
} from "@/lib/engine-presets";
import { PendingButton } from "@/lib/interactive";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Layers, Lock, Plus, Save, ShieldAlert, Trash2 } from "lucide-react";

const input =
  "touch-h w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent";

function CreateEngine({ canEdit }: { canEdit: boolean }) {
  const [type, setType] = useState<EngineType>("own-keys");
  return (
    <form action={createEngineAction}>
      <Card>
        <CardHeader className="pb-3 border-b border-line/50">
          <CardTitle className="text-sm font-semibold">Create an engine</CardTitle>
          <CardDescription className="text-xs">
            Name it and choose what kind it is. An engine has one kind, its own keys and limits, and the sites you
            assign to it.
          </CardDescription>
        </CardHeader>
        <CardContent className="pt-5 space-y-4">
          <label className="block space-y-1.5 text-xs font-semibold text-ink">
            Engine name
            <input name="engine_name" required disabled={!canEdit} placeholder="e.g. My blogs, or Client sites" className={input} />
          </label>
          <div role="radiogroup" aria-label="Engine kind" className="grid gap-2.5 md:grid-cols-2">
            {ENGINE_TYPES.map((t) => {
              const selected = type === t;
              return (
                <label
                  key={t}
                  className={`flex flex-col gap-1.5 rounded-xl border p-3.5 cursor-pointer transition-all ${
                    selected ? "border-accent bg-accent/10 ring-1 ring-accent" : "border-line bg-card hover:bg-surface/30"
                  }`}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className={`text-sm font-bold ${selected ? "text-accent" : "text-ink"}`}>{ENGINE_TYPE_INFO[t].label}</span>
                    <input
                      type="radio"
                      name="engine_type"
                      value={t}
                      checked={selected}
                      disabled={!canEdit}
                      onChange={() => setType(parseEngineType(t) ?? "own-keys")}
                      className="h-3.5 w-3.5 accent-accent"
                    />
                  </span>
                  <span className="text-[11px] leading-snug text-ink-faint">{ENGINE_TYPE_INFO[t].summary}</span>
                  <ul className="list-disc pl-4 text-[11px] leading-snug text-ink-faint space-y-0.5">
                    {ENGINE_TYPE_INFO[t].bullets.map((b) => (
                      <li key={b}>{b}</li>
                    ))}
                  </ul>
                </label>
              );
            })}
          </div>
          {canEdit ? (
            <div className="flex justify-end">
              <PendingButton
                pendingLabel="Creating…"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-accent text-white font-mono text-xs font-semibold shadow-xs hover:brightness-110 cursor-pointer"
                leftIcon={<Plus className="h-3.5 w-3.5" />}
              >
                Create engine
              </PendingButton>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </form>
  );
}

/** This engine's own OpenRouter / Tavily / Cloudflare / Discord. Anything left empty uses Shared services. */
function EngineServices({ e, canEdit }: { e: EngineProfile; canEdit: boolean }) {
  return (
    <div className="space-y-3 border-t border-line/50 pt-4">
      <div>
        <p className="text-xs font-semibold text-ink">This engine&apos;s own services (optional)</p>
        <p className="text-[11px] text-ink-faint">
          Sites on this engine use these instead of the Shared services at the top of the page. Leave a box empty to use the shared one.
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        {SECRET_SETTINGS.map((f) => {
          const k = f.name.toLowerCase();
          const saved = Boolean(e.secrets_set[`services_${k}`]);
          return (
            <div key={f.name} className="space-y-1.5">
              <label htmlFor={`s-${e.slug}-${k}`} className="flex items-center justify-between text-xs font-semibold text-ink">
                {f.label}
                <Badge variant="outline" className="text-[10px] py-0 px-1.5">{saved ? "Saved" : "Uses shared"}</Badge>
              </label>
              <input
                id={`s-${e.slug}-${k}`}
                name={`svc_${k}`}
                type="password"
                autoComplete="off"
                disabled={!canEdit}
                placeholder={saved ? "•••••••• saved. Leave blank to keep" : f.hint}
                className={input}
              />
              {saved ? (
                <label className="flex items-center gap-1.5 text-[11px] text-ink-faint cursor-pointer">
                  <input type="checkbox" name={`clear_svc_${k}`} value="1" className="h-3 w-3 accent-accent rounded" />
                  Remove it and use the shared one
                </label>
              ) : null}
            </div>
          );
        })}
        {TEXT_SETTINGS.map((f) => {
          const k = f.name.toLowerCase();
          return (
            <label key={f.name} className="block space-y-1.5 text-xs font-semibold text-ink">
              {f.label}
              <input
                name={`svc_${k}`}
                defaultValue={(e.settings.services as Record<string, string> | undefined)?.[k] ?? ""}
                disabled={!canEdit}
                placeholder={f.hint}
                className={input}
              />
            </label>
          );
        })}
      </div>
    </div>
  );
}

function EngineCard({ e, canEdit }: { e: EngineProfile; canEdit: boolean }) {
  const saas = e.kind === "saas";
  const lim = e.settings.limits ?? {};
  return (
    <Card>
      <CardHeader className="pb-3 border-b border-line/50">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Layers className="h-4 w-4 shrink-0 text-accent" />
            <CardTitle className="text-sm font-bold truncate">{e.name}</CardTitle>
            <Badge variant="outline" className="text-[10px]">{ENGINE_TYPE_INFO[e.kind].label}</Badge>
          </div>
          <span className="text-xs text-ink-faint">
            {e.sites.length} {e.sites.length === 1 ? "site" : "sites"}
          </span>
        </div>
        <CardDescription className="text-xs">
          {e.sites.length ? (
            e.sites.map((s, i) => (
              <span key={s.slug}>
                {i ? ", " : ""}
                <Link href={`/sites/${encodeURIComponent(s.slug)}`} className="text-accent hover:underline">
                  {s.name || s.slug}
                </Link>
              </span>
            ))
          ) : (
            <>No sites yet. Assign one under Sites → the site → AI key &amp; limits → Engine.</>
          )}
        </CardDescription>
      </CardHeader>
      <CardContent className="pt-4">
        <form action={updateEngineAction} className="space-y-4">
          <input type="hidden" name="engine_slug" value={e.slug} />
          {saas ? (
            <>
              <div className="grid gap-4 md:grid-cols-2">
                <div className="space-y-1.5">
                  <label htmlFor={`k-${e.slug}`} className="flex items-center justify-between text-xs font-semibold text-ink">
                    Shared Gemini key
                    <Badge variant="outline" className="text-[10px] py-0 px-1.5">
                      {e.secrets_set.ai_gemini_api_key ? "Saved" : "Not set"}
                    </Badge>
                  </label>
                  <input
                    id={`k-${e.slug}`}
                    name="gemini_api_key"
                    type="password"
                    autoComplete="off"
                    disabled={!canEdit}
                    placeholder={e.secrets_set.ai_gemini_api_key ? "•••••••• saved. Leave blank to keep" : "AIza…"}
                    className={input}
                  />
                  {e.secrets_set.ai_gemini_api_key ? (
                    <label className="flex items-center gap-1.5 text-[11px] text-ink-faint cursor-pointer">
                      <input type="checkbox" name="clear_key" value="1" className="h-3 w-3 accent-accent rounded" />
                      Remove the saved key when I save
                    </label>
                  ) : null}
                  <p className="text-[11px] text-ink-faint">Every site on this engine writes with it. Use a paid key.</p>
                </div>
                <div className="space-y-1.5">
                  <label htmlFor={`r-${e.slug}`} className="text-xs font-semibold text-ink">Router address (advanced, optional)</label>
                  <input
                    id={`r-${e.slug}`}
                    name="gemini_base_url"
                    defaultValue={e.settings.ai?.gemini_base_url ?? ""}
                    disabled={!canEdit}
                    placeholder="http://router:8787/v1"
                    className={input}
                  />
                  <p className="text-[11px] text-ink-faint">Only if your host runs a gemini-free-router for this key.</p>
                </div>
              </div>
              <div className="grid gap-4 sm:grid-cols-3">
                {(
                  [
                    ["monthly_usd", "AI spend per site per month (USD)", e.settings.budget?.monthly_usd],
                    ["articles_per_month", "Articles per site per month", lim.articles_per_month],
                    ["requests_per_minute", "API calls per minute, per site key", lim.requests_per_minute],
                  ] as const
                ).map(([name, label, value]) => (
                  <label key={name} className="block space-y-1.5 text-xs font-semibold text-ink">
                    {label}
                    <input
                      name={name}
                      type="number"
                      min={0}
                      step="any"
                      inputMode="decimal"
                      defaultValue={value ?? ""}
                      disabled={!canEdit}
                      placeholder="no limit"
                      className={input}
                    />
                  </label>
                ))}
              </div>
              <p className="text-[11px] text-ink-faint">A site can set its own limit, which wins over these.</p>
            </>
          ) : (
            <p className="text-xs text-ink-dim">
              There is no shared Gemini key. Each site on this engine uses the Gemini key you give it under Sites → the site → AI key
              &amp; limits, so each one uses its own free tier.
            </p>
          )}
          <EngineServices e={e} canEdit={canEdit} />
          {canEdit ? (
            <div className="flex justify-end border-t border-line/50 pt-3">
              <PendingButton
                pendingLabel="Saving…"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-accent text-white font-mono text-xs font-semibold shadow-xs hover:brightness-110 cursor-pointer"
                leftIcon={<Save className="h-3.5 w-3.5" />}
              >
                Save engine
              </PendingButton>
            </div>
          ) : null}
        </form>
        {canEdit ? (
          <form action={deleteEngineAction} className="mt-3 border-t border-line/50 pt-3">
            <input type="hidden" name="engine_slug" value={e.slug} />
            <PendingButton
              confirmMessage={`Delete the engine "${e.name}"? Its sites must be moved to another engine first.`}
              confirmTitle="Delete this engine"
              confirmButtonLabel="Delete"
              confirmVariant="danger"
              pendingLabel="Deleting…"
              className="inline-flex items-center gap-1.5 text-xs text-rose-500 hover:text-rose-600 cursor-pointer"
              leftIcon={<Trash2 className="h-3.5 w-3.5" />}
            >
              Delete engine
            </PendingButton>
          </form>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function EnginesManager({ engines, encrypted, canEdit }: { engines: EngineProfile[]; encrypted: boolean; canEdit: boolean }) {
  return (
    <div className="space-y-6">
      {encrypted ? (
        <div className="flex items-start gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-3 text-xs text-ink-dim">
          <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" />
          <span>Keys you save here are stored encrypted, and are never shown again.</span>
        </div>
      ) : (
        <div className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-500/5 p-3 text-xs text-ink-dim">
          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500" />
          <span>
            This engine has no encryption key, so saved keys are stored as plain text in its database (still never shown
            again). Ask whoever hosts it to set <code>SECRETS_KEY</code>, then save your keys again.
          </span>
        </div>
      )}
      {engines.map((e) => (
        <EngineCard key={e.slug} e={e} canEdit={canEdit} />
      ))}
      <CreateEngine canEdit={canEdit} />
    </div>
  );
}
