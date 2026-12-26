// The "Engine settings" page: the two kinds of engine, and the services every engine shares. Pure (client + server).
// Everything here is stored by the engine (lib/platform_settings.py), not in a file on the server.

export const ENGINE_TYPES = ["own-keys", "saas"] as const;
export type EngineType = (typeof ENGINE_TYPES)[number];

export function parseEngineType(v: unknown): EngineType | undefined {
  const s = String(v ?? "");
  return (ENGINE_TYPES as readonly string[]).includes(s) ? (s as EngineType) : undefined;
}

export const ENGINE_TYPE_INFO: Record<EngineType, { label: string; summary: string; bullets: string[] }> = {
  "own-keys": {
    label: "My own sites, a Gemini key each",
    summary: "Every site writes on its own Gemini key, so you use the free tier of each one.",
    bullets: [
      "Give each site its key under Sites → the site → AI key & limits",
      "A site that reaches its limit never stops the others",
      "No limits to set (free-tier keys cost nothing)",
    ],
  },
  saas: {
    label: "Sites I host for others, one AI key",
    summary: "One shared AI key serves every site, and each site gets limits so none can use up the pool.",
    bullets: [
      "Save one shared Gemini key on the engine (use a paid one)",
      "Each site gets the engine's limits, which you can change per site",
      "A separate API key for each site, under Sites → the site → API keys",
    ],
  },
};

export interface SettingField {
  name: string;
  label: string;
  hint: string;
}

/** Secret keys: typed once, stored encrypted by the engine, never shown again. */
export const SECRET_SETTINGS: readonly SettingField[] = [
  { name: "OPENROUTER_API_KEY", label: "OpenRouter key", hint: "Backup models when Gemini is busy or out of quota" },
  { name: "TAVILY_API_KEY", label: "Tavily key", hint: "Finds real sources before a post is written" },
  { name: "CLOUDFLARE_API_TOKEN", label: "Cloudflare API token", hint: "AI image generation" },
  { name: "PEXELS_API_KEY", label: "Pexels key", hint: "Stock photos. Pexels is not giving out new keys, so only if you have one" },
  { name: "DISCORD_WEBHOOK_URL", label: "Discord webhook", hint: "Alerts: budgets, failures, a post waiting for review" },
  { name: "DATAFORSEO_PASSWORD", label: "DataForSEO API password", hint: "Real search volume and difficulty. Paid per lookup. Leave empty to keep using free sources" },
];

/** Plain values (not secret). */
export const TEXT_SETTINGS: readonly SettingField[] = [
  { name: "CLOUDFLARE_ACCOUNT_ID", label: "Cloudflare account ID", hint: "Goes with the token above" },
  { name: "DATAFORSEO_LOGIN", label: "DataForSEO API login", hint: "Goes with the DataForSEO password" },
  { name: "SEO_DATA_DAILY_LIMIT", label: "DataForSEO lookups per day", hint: "Protects your balance. 50 when empty" },
];

/** Which model reviews a new draft. Empty is the default. */
export const JUDGE_MODELS: readonly (readonly [string, string])[] = [
  ["", "DeepSeek V4 Flash (default, needs an OpenRouter key)"],
  ["gemini-3.8-flash", "Gemini 3.8 Flash"],
  ["gemini-3.6-flash", "Gemini 3.6 Flash"],
  ["gemini-3.1-flash-lite", "Gemini 3.1 Flash Lite (cheapest)"],
];

export interface SettingState {
  kind: string;
  source: "console" | "environment" | "unset";
  set: boolean;
  value?: string;
}
