// The "AI & engine" page: the keys every site shares. Pure (client + server).
// Everything here is stored by the engine (lib/platform_settings.py), not in a file on the server.

export interface SettingField {
  name: string;
  label: string;
  hint: string;
}

/** Secret keys: typed once, stored encrypted by the engine, never shown again. */
export const SECRET_SETTINGS: readonly SettingField[] = [
  { name: "GEMINI_API_KEY", label: "Gemini key", hint: "Writes for every site that has no key of its own" },
  { name: "OPENROUTER_API_KEY", label: "OpenRouter key", hint: "Backup models when Gemini is busy or out of quota" },
  { name: "TAVILY_API_KEY", label: "Tavily key", hint: "Finds real sources before a post is written" },
  { name: "CLOUDFLARE_API_TOKEN", label: "Cloudflare API token", hint: "AI image generation" },
  { name: "PEXELS_API_KEY", label: "Pexels key", hint: "Stock photos. Pexels is not giving out new keys, so only if you have one" },
  { name: "DISCORD_WEBHOOK_URL", label: "Discord webhook", hint: "Alerts: budgets, failures, a post waiting for review" },
  { name: "DATAFORSEO_PASSWORD", label: "DataForSEO API password", hint: "Real search volume and difficulty. Paid per lookup. Leave empty to keep using free sources" },
];

/** Plain values (not secret). */
export const TEXT_SETTINGS: readonly SettingField[] = [
  { name: "GFR_BASE_URL", label: "Your own router address (advanced)", hint: "Leave empty unless you run a router yourself" },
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
