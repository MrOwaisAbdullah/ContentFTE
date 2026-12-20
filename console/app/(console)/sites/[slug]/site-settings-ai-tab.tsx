"use client";

// AI connection and plan limits tab of the site settings screen.
// Two ways a site gets its Gemini access (see lib/ai_provider.py in the engine):
//   pooled  the engine's shared key / router. Limits below keep one site from using up the pool.
//   own     this site has its own router address (a gemini-free-router holding its key) or its own key.
import { Badge } from "@/components/ui/badge";
import { ClearSecret, type SecretsSet } from "./site-settings-shared";

export interface AiTabProps {
  engines: { slug: string; name: string; kind: string }[];
  engineSlug: string;
  setEngineSlug: (v: string) => void;
  aiMode: "pooled" | "own";
  setAiMode: (v: "pooled" | "own") => void;
  routerUrl: string;
  setRouterUrl: (v: string) => void;
  routerToken: string;
  setRouterToken: (v: string) => void;
  geminiKey: string;
  setGeminiKey: (v: string) => void;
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

export function AiTab(p: AiTabProps) {
  const own = p.aiMode === "own";
  return (
    <div className="space-y-6 animate-fadeIn">
      <div className="space-y-1.5">
        <label htmlFor="engine_slug" className="block text-xs font-semibold uppercase tracking-wider text-ink">
          Engine
        </label>
        <select
          id="engine_slug"
          name="engine_slug"
          value={p.engineSlug}
          onChange={(e) => p.setEngineSlug(e.target.value)}
          className={input}
        >
          <option value="">None (use the shared defaults)</option>
          {p.engines.map((e) => (
            <option key={e.slug} value={e.slug}>
              {e.name}
            </option>
          ))}
        </select>
        <p className="text-[11px] text-ink-faint">
          {p.engines.length
            ? "The engine this site belongs to. Its shared key and limits apply here unless you set this site's own below."
            : "No engines yet. Create one under Engine settings, then assign this site to it."}
        </p>
      </div>

      <div className="space-y-2">
        <span className="block text-xs font-semibold uppercase tracking-wider text-ink" id="ai-mode-label">
          Where does this site&apos;s writing come from?
        </span>
        <div role="radiogroup" aria-labelledby="ai-mode-label" className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
          {(
            [
              ["pooled", "The engine's shared AI key", "Uses the key the engine was started with. The limits below stop this site from using more than its share."],
              ["own", "This site's own Gemini connection", "This site spends its own Gemini quota. If it hits its limit, your other sites keep writing."],
            ] as const
          ).map(([value, label, sub]) => {
            const selected = p.aiMode === value;
            return (
              <label
                key={value}
                className={`flex flex-col p-3 rounded-xl border cursor-pointer transition-all ${
                  selected ? "border-accent bg-accent/10 ring-1 ring-accent" : "border-line bg-card hover:bg-surface/30"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className={`text-xs font-bold ${selected ? "text-accent" : "text-ink"}`}>{label}</span>
                  <input
                    type="radio"
                    name="ai_mode"
                    value={value}
                    checked={selected}
                    onChange={() => p.setAiMode(value)}
                    className="h-3.5 w-3.5 accent-accent"
                  />
                </div>
                <span className="mt-1 text-[11px] text-ink-faint leading-snug">{sub}</span>
              </label>
            );
          })}
        </div>
      </div>

      <div className="space-y-4 rounded-xl border border-line p-3.5 bg-surface/20" hidden={!own}>
        <div className="space-y-1.5">
          <label htmlFor="ai_gemini_key" className="block text-xs font-semibold text-ink">
            Gemini API key <span className="font-normal text-ink-faint">(recommended)</span>
          </label>
          <input
            id="ai_gemini_key"
            name="ai_gemini_api_key"
            type="password"
            autoComplete="off"
            value={p.geminiKey}
            onChange={(e) => p.setGeminiKey(e.target.value)}
            placeholder={p.secretHint("ai_gemini_api_key", "AIza…")}
            className={input}
          />
          <ClearSecret flag="ai_gemini_api_key" label="Gemini key" saved={Boolean(p.secretsSet.ai_gemini_api_key)} />
          <p className="text-[11px] text-ink-faint">
            Stored encrypted and never shown again. Use a key from the account that owns this site. Google counts the
            free tier per Google Cloud project, not per key.
          </p>
        </div>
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
            placeholder="http://router-blog2:8787/v1"
            className={input}
          />
          <p className="text-[11px] text-ink-faint">
            A gemini-free-router that holds this site&apos;s Gemini key and spreads its free-tier limits across models.
            Only if your host runs one for this site. Most sites just use the key below.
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
              Applies to this site&apos;s API keys (Site API keys, below). The console itself is not limited.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
