"use client";

// This site's keys and limits. A box left empty uses the shared key from the "AI & engine" page.
import { AlertCircle, CheckCircle2, RefreshCw } from "lucide-react";
import type { AiTestView } from "@/actions/instances";
import type { SiteSetup } from "@/lib/engine";
import { Badge } from "@/components/ui/badge";
import { Alert, BTN_GHOST } from "@/lib/ui";
import { GeminiGuide, HowTo } from "@/components/guides";
import { ClearSecret, type SecretsSet } from "./site-settings-shared";

export interface AiTabProps {
  useRouter: boolean;
  setUseRouter: (v: boolean) => void;
  cloudflareAccountId: string;
  routerUrl: string;
  setRouterUrl: (v: string) => void;
  routerToken: string;
  setRouterToken: (v: string) => void;
  geminiKey: string;
  setGeminiKey: (v: string) => void;
  /** Which providers this site can write with now; null when the setup call failed. */
  ai: SiteSetup["ai"] | null;
  testResult: AiTestView | null;
  isTesting: boolean;
  onTest: () => void;
  /** Guided setup: leave the limits out (they are not saved from there). */
  simple?: boolean;
  monthlyBudget: string;
  setMonthlyBudget: (v: string) => void;
  articlesPerMonth: string;
  setArticlesPerMonth: (v: string) => void;
  requestsPerMinute: string;
  setRequestsPerMinute: (v: string) => void;
  secretHint: (flag: string, empty: string) => string;
  secretsSet: SecretsSet;
  usage?: { articles_used: number; articles_limit: number | null } | null;
  budget?: { mtd_usd: number; cap_usd: number | null } | null;
}

const input =
  "w-full px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent";

const KEY_SOURCE = {
  site: "This site has its own Gemini key.",
  engine: "Uses the shared Gemini key.",
  shared: "Uses the shared Gemini key. Type a key here to give this site its own.",
  "": "No Gemini key is set up.",
} as const;

export function AiTab(p: AiTabProps) {
  const ready = p.ai ? p.ai.ready : Boolean(p.secretsSet.ai_gemini_api_key) || null;
  return (
    <div className="space-y-6 animate-fadeIn">
      {ready === false ? <Alert tone="warn">Nothing can be written until an AI key is added.</Alert> : null}
      <HowTo title="How to get a Gemini key" open={ready === false}>
        <GeminiGuide />
      </HowTo>

      <div className="space-y-1.5">
        <label htmlFor="ai_gemini_key" className="block text-xs font-semibold text-ink">
          Gemini API key
        </label>
        <input
          id="ai_gemini_key"
          name="ai_gemini_api_key"
          type="password"
          autoComplete="off"
          value={p.geminiKey}
          onChange={(e) => p.setGeminiKey(e.target.value)}
          placeholder={p.secretHint("ai_gemini_api_key", "Paste your key")}
          className={input}
        />
        <ClearSecret flag="ai_gemini_api_key" label="Gemini key" saved={Boolean(p.secretsSet.ai_gemini_api_key)} />
        <label className="flex items-start gap-1.5 text-xs text-ink cursor-pointer">
          <input type="checkbox" name="ai_use_router" value="1" checked={p.useRouter} onChange={(e) => p.setUseRouter(e.target.checked)} className="mt-0.5 h-3.5 w-3.5 accent-accent rounded" />
          <span>Use the router for this site&apos;s key. Tick it for a free key, so writing stays within its limits.</span>
        </label>
        <p className="text-[11px] text-ink-faint">
          {p.ai ? `${KEY_SOURCE[p.ai.gemini]}${p.ai.openrouter ? " An OpenRouter key is also set up." : ""} ` : ""}
          A saved key is stored encrypted and never shown again.
        </p>
      </div>

      <div className="space-y-2">
        <button type="button" onClick={p.onTest} disabled={p.isTesting} className={`touch-h ${BTN_GHOST}`}>
          <RefreshCw className={`h-3.5 w-3.5 ${p.isTesting ? "animate-spin" : ""}`} aria-hidden />
          {p.isTesting ? "Testing…" : "Test AI key"}
        </button>
        <div role="status" aria-live="polite" className="space-y-1.5">
          {p.testResult &&
            (p.testResult.checks.length ? p.testResult.checks : [{ provider: "", ok: false, message: p.testResult.message }]).map(
              (check) => (
                <p key={check.provider} className="flex items-start gap-2 rounded-lg border border-line p-2 text-xs text-ink">
                  {check.ok ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-500" aria-hidden />
                  ) : (
                    <AlertCircle className="h-4 w-4 shrink-0 text-rose-500" aria-hidden />
                  )}
                  <span className="min-w-0 break-words">
                    <span className="font-semibold">{check.ok ? "Working. " : "Not working. "}</span>
                    {check.message}
                  </span>
                </p>
              ),
            )}
        </div>
      </div>

      <details className="rounded-xl border border-line bg-surface/20 px-3.5 py-2.5">
        <summary className="touch-h cursor-pointer select-none text-xs font-semibold text-ink-dim">Advanced</summary>
        <div className="space-y-4 pt-3">
          <div className="space-y-1.5">
            <label htmlFor="ai_router_url" className="block text-xs font-semibold text-ink">
              Router address <span className="font-normal text-ink-faint">(advanced, optional)</span>
            </label>
            <input
              id="ai_router_url"
              name="ai_gemini_base_url"
              type="url"
              value={p.routerUrl}
              onChange={(e) => p.setRouterUrl(e.target.value)}
              placeholder="optional"
              className={input}
            />
            <p className="text-[11px] text-ink-faint">
              Only for a router you run yourself. The tick box above needs nothing here.
            </p>
          </div>
          <div className="space-y-1.5">
            <label htmlFor="ai_router_token" className="block text-xs font-semibold text-ink">
              Router token <span className="font-normal text-ink-faint">(only if the router has one)</span>
            </label>
            <input
              id="ai_router_token"
              name="ai_router_token"
              type="password"
              autoComplete="off"
              value={p.routerToken}
              onChange={(e) => p.setRouterToken(e.target.value)}
              placeholder={p.secretHint("ai_router_token", "optional")}
              className={input}
            />
            <ClearSecret flag="ai_router_token" label="router token" saved={Boolean(p.secretsSet.ai_router_token)} />
          </div>
        </div>
      </details>

      {p.simple ? null : (
        <details className="rounded-xl border border-line bg-surface/20 px-3.5 py-2.5">
          <summary className="touch-h cursor-pointer select-none text-xs font-semibold text-ink-dim">This site&apos;s own keys for other services</summary>
          <div className="space-y-4 pt-3">
            <p className="text-[11px] text-ink-faint">Leave a box empty to use the shared key. Saved keys are encrypted and never shown again.</p>
            {(
              [
                ["svc_openrouter_api_key", "services_openrouter_api_key", "OpenRouter key"],
                ["svc_tavily_api_key", "services_tavily_api_key", "Tavily key"],
                ["svc_cloudflare_api_token", "services_cloudflare_api_token", "Cloudflare API token"],
              ] as const
            ).map(([name, flag, label]) => (
              <div key={name} className="space-y-1.5">
                <label htmlFor={name} className="block text-xs font-semibold text-ink">{label}</label>
                <input id={name} name={name} type="password" autoComplete="off" placeholder={p.secretHint(flag, "Uses the shared key")} className={input} />
                <ClearSecret flag={flag} label={label} saved={Boolean(p.secretsSet[flag])} />
              </div>
            ))}
            <div className="space-y-1.5">
              <label htmlFor="svc_cloudflare_account_id" className="block text-xs font-semibold text-ink">Cloudflare account ID</label>
              <input id="svc_cloudflare_account_id" name="svc_cloudflare_account_id" defaultValue={p.cloudflareAccountId} placeholder="Uses the shared account" className={input} />
              <p className="text-[11px] text-ink-faint">Goes with the token above: give both or neither.</p>
            </div>
          </div>
        </details>
      )}

      {p.simple ? null : (
      <div className="space-y-3 pt-2 border-t border-line/60">
        <div className="flex items-center gap-2">
          <span className="block text-xs font-semibold uppercase tracking-wider text-ink">Limits for this site</span>
          <Badge variant="outline" className="text-[10px] py-0 px-1.5">
            blank = engine default · 0 = no limit
          </Badge>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
            <label htmlFor="limit_budget" className="block text-xs font-semibold text-ink">
              Spend per month (USD)
            </label>
            <input
              id="limit_budget"
              name="budget_monthly_usd"
              type="number"
              min={0}
              step="0.01"
              inputMode="decimal"
              value={p.monthlyBudget}
              onChange={(e) => p.setMonthlyBudget(e.target.value)}
              placeholder="engine default"
              className={input}
            />
            <p className="text-[11px] text-ink-faint">
              {p.budget ? `$${p.budget.mtd_usd.toFixed(2)} used this month. ` : ""}Writing and image generation stop at
              the cap; publishing and reading keep working.
            </p>
          </div>
          <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
            <label htmlFor="limit_articles" className="block text-xs font-semibold text-ink">
              Articles per month
            </label>
            <input
              id="limit_articles"
              name="limit_articles_per_month"
              type="number"
              min={0}
              step="1"
              inputMode="numeric"
              value={p.articlesPerMonth}
              onChange={(e) => p.setArticlesPerMonth(e.target.value)}
              placeholder="engine default"
              className={input}
            />
            <p className="text-[11px] text-ink-faint">
              {p.usage ? `${p.usage.articles_used} written this month. ` : ""}A rewrite of an article already counted
              this month is free.
            </p>
          </div>
          <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
            <label htmlFor="limit_rpm" className="block text-xs font-semibold text-ink">
              API calls per minute, per key
            </label>
            <input
              id="limit_rpm"
              name="limit_requests_per_minute"
              type="number"
              min={0}
              step="1"
              inputMode="numeric"
              value={p.requestsPerMinute}
              onChange={(e) => p.setRequestsPerMinute(e.target.value)}
              placeholder="engine default"
              className={input}
            />
            <p className="text-[11px] text-ink-faint">
              Applies to the keys on the API keys tab. This console is not limited.
            </p>
          </div>
        </div>
      </div>
      )}
    </div>
  );
}
