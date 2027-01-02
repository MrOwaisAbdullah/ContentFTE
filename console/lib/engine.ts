import "server-only";
import { currentInstance } from "./instances";
import { redactSiteList } from "./site-secrets";
import { currentUser } from "./session";

export class EngineError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** Reads should fail fast so one hung engine can't freeze every page (CON-06). */
const READ_TIMEOUT_MS = 8_000;
/** Mutations (generate / publish / run stage) legitimately take much longer. */
const WRITE_TIMEOUT_MS = 180_000;

type EngineInit = RequestInit & { json?: unknown; timeoutMs?: number };

/**
 * Engine call against the currently selected instance (cookie-switched).
 *
 * Site responses are returned with secrets stripped (see lib/site-secrets.ts):
 * the engine's GET /sites includes the raw settings JSON, and these results are
 * routinely passed to client components. Use `engineUnredacted` only inside a
 * server action that must merge with the stored values.
 */
export async function engine<T = unknown>(path: string, init?: EngineInit): Promise<T> {
  return redactSiteList(await engineUnredacted<T>(path, init));
}

/** Like `engine()` but WITHOUT secret redaction. Server actions only — never pass the result to the client. */
export async function engineUnredacted<T = unknown>(path: string, init?: EngineInit): Promise<T> {
  const { json, headers, timeoutMs, ...rest } = init ?? {};
  // Data-access-layer check: layouts don't re-run on client navigation and
  // server actions are public POST endpoints, so never rely on the page/middleware
  // alone before talking to an engine with the operator's key.
  const user = await currentUser();
  if (!user) throw new EngineError(401, "401 not signed in");
  const inst = await currentInstance();
  const method = (rest.method || "GET").toUpperCase();
  const limit = timeoutMs ?? (method === "GET" ? READ_TIMEOUT_MS : WRITE_TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(`${inst.baseUrl}/sdk/v1${path}`, {
      ...rest,
      cache: "no-store",
      signal: rest.signal ?? AbortSignal.timeout(limit),
      headers: {
        ...(json !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(inst.apiKey ? { "X-Site-Key": inst.apiKey } : {}),
        // CON-13: the engine stamps this user on every audit row the request writes
        "X-Operator": user.name,
        ...(headers as Record<string, string> | undefined),
      },
      body: json !== undefined ? JSON.stringify(json) : (rest.body as BodyInit | undefined),
    });
  } catch (e) {
    if (e instanceof Error && (e.name === "TimeoutError" || e.name === "AbortError")) {
      throw new EngineError(504, `504 engine '${inst.name}' did not answer within ${Math.round(limit / 1000)}s`);
    }
    throw new EngineError(503, `503 engine '${inst.name}' unreachable at ${inst.baseUrl}`);
  }
  // Anything that changes something makes the remembered lists out of date.
  if (method !== "GET") clearEngineCache();
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    const detail =
      (data as { detail?: string } | null)?.detail ||
      (data as { error?: string } | null)?.error ||
      text.slice(0, 300);
    // `next` is the engine's own advice on what to do about it. The number stays out of the text people read
    // (it is on `.status`).
    const next = (data as { next?: unknown } | null)?.next;
    const sentence = (s: string) => (/[.!?]$/.test(s) ? s : `${s}.`);
    throw new EngineError(res.status, typeof next === "string" && next ? `${sentence(detail)} ${sentence(next)}` : detail);
  }
  return data as T;
}

/**
 * Short in-memory TTL cache for cheap, slow-changing GETs (plan F.24): site
 * list, engine list, sidebar counts. Concurrent callers share one in-flight
 * request; failures are never cached. Keyed by engine base URL + path.
 *
 * On globalThis because Next builds actions called from client components as a second copy of this module: with a
 * plain constant, clearEngineCache() in such an action emptied its own copy and the next page still read the old one.
 */
type GetCache = Map<string, { expires: number; promise: Promise<unknown> }>;
const shared = globalThis as typeof globalThis & { __consoleGetCache?: GetCache };
const GET_CACHE: GetCache = (shared.__consoleGetCache ??= new Map());

export async function engineCached<T = unknown>(
  path: string,
  ttlMs = 5_000,
  init?: EngineInit,
): Promise<T> {
  const method = (init?.method || "GET").toUpperCase();
  if (method !== "GET" || init?.body !== undefined || init?.json !== undefined) {
    return engine<T>(path, init);
  }
  const user = await currentUser();
  if (!user) throw new EngineError(401, "401 not signed in");
  const inst = await currentInstance();
  const key = `${inst.baseUrl}|${path}`;
  const now = Date.now();
  const hit = GET_CACHE.get(key);
  if (hit && hit.expires > now) return hit.promise as Promise<T>;

  const promise = engine<T>(path, init);
  GET_CACHE.set(key, { expires: now + ttlMs, promise });
  try {
    return await promise;
  } catch (e) {
    // Don't pin an error response; the next caller may reach a healthy engine.
    if (GET_CACHE.get(key)?.promise === promise) GET_CACHE.delete(key);
    throw e;
  }
}

type View = { at: number; value: Promise<unknown>; refreshing?: boolean };
const viewShared = globalThis as typeof globalThis & { __consoleViewCache?: Map<string, View> };
const VIEW_CACHE = (viewShared.__consoleViewCache ??= new Map<string, View>());
const VIEW_FRESH_MS = 10_000;
const VIEW_MAX_MS = 60_000;

/**
 * A read for a list or overview page. The engine is a slow round trip away, so an answer up to a minute old is shown
 * at once and a new one is fetched behind it. Saving anything forgets them all. Not for a page that polls a running job
 * or fills a form with stored values: use `engine()` there.
 */
export async function engineView<T = unknown>(path: string, init?: { timeoutMs?: number }): Promise<T> {
  const user = await currentUser();
  if (!user) throw new EngineError(401, "401 not signed in");
  const inst = await currentInstance();
  const key = `${inst.baseUrl}|${path}`;
  const hit = VIEW_CACHE.get(key);
  const age = hit ? Date.now() - hit.at : Infinity;
  if (hit && age < VIEW_MAX_MS) {
    if (age >= VIEW_FRESH_MS && !hit.refreshing) {
      hit.refreshing = true;
      const value = engine<T>(path, init);
      value.then(
        // Only if nothing was saved meanwhile: the answer may have been read before the change.
        () => { if (VIEW_CACHE.get(key) === hit) VIEW_CACHE.set(key, { at: Date.now(), value }); },
        () => { hit.refreshing = false; },
      );
    }
    return hit.value as Promise<T>;
  }
  const entry: View = { at: Date.now(), value: engine<T>(path, init) };
  VIEW_CACHE.set(key, entry);
  try {
    return (await entry.value) as T;
  } catch (e) {
    if (VIEW_CACHE.get(key) === entry) VIEW_CACHE.delete(key);
    throw e;
  }
}

/** Forget every remembered GET response. */
export function clearEngineCache() {
  GET_CACHE.clear();
  VIEW_CACHE.clear();
}

export interface SiteInfo {
  id: number;
  slug: string;
  name: string;
  site_type: string;
  base_url: string;
  publish_mode?: string;
  /** Secrets are stripped by `engine()`; see `secrets_set` for which exist. */
  settings?: Record<string, unknown>;
  /** Which known secrets are stored (e.g. `wp_app_password`) — values never leave the server. */
  secrets_set?: Record<string, boolean>;
  has_key?: boolean;
  created_at?: string | null;
}

export interface SiteList {
  sites: SiteInfo[];
  count: number;
}

import type { KeyScope } from "./key-scopes";
import type { PictureServices } from "./image-result";
import type { Handover, ReviewRaw } from "./review";

/** One per-site API key as listed by the engine — never the secret, never the hash. */
export interface SiteKey {
  id: number;
  prefix: string;
  label: string;
  scopes: KeyScope[];
  created_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  active: boolean;
}

/** GET /sites/{slug}/keys */
export interface SiteKeysView {
  site: string;
  keys: SiteKey[];
  active: number;
}

/** One key for an outside assistant (Claude, ChatGPT, ...), without the key itself. */
export interface AssistantKey {
  id: number;
  prefix: string;
  label: string;
  /** The one site it works for; null with `all_sites`. */
  site: string | null;
  all_sites: boolean;
  /** Apps signed in with it now. */
  apps: string[];
  last_used_at: string | null;
  active: boolean;
}

/** GET /assistant-keys. `address`: what an app connects to, "" while the online server is not set up. */
export interface AssistantKeysView {
  keys: AssistantKey[];
  active: number;
  address: string;
}

/** GET /articles/{id}/gate — the engine's deterministic quality gate (plan SEO-01). */
export interface ArticleGate {
  id: number;
  /** false → approval is refused unless forced (when `enforced`). */
  pass: boolean;
  enforced: boolean;
  /** Provable failures: unsupported claims, failed draft checks, eval floor, broken links. */
  blocking: string[];
  /** Advisory: AEO lint, missing research / sub-scores. */
  warnings: string[];
  assessed_at: string;
}

/** GET /stages — one finished `stage.run` audit row (console Wave 5). */
export interface StageRun {
  id: number;
  stage: string;
  ok: boolean;
  detail: string;
  duration_ms: number;
  started_at: string;
  finished_at: string | null;
}

/** GET /stages — history + last-run rollup + live running set. */
export interface StagesView {
  running: string[];
  last: Record<string, StageRun>;
  history: StageRun[];
  count: number;
}

/** GET /sites/{slug}/health — ledger + WP config + live probes (spec §5.6). */
export interface SiteCadenceStatus {
  frequency: "manual" | "daily" | "every_2_days" | "twice_a_week" | "weekly" | "biweekly" | "monthly" | string;
  max_posts_per_cadence: number;
  require_approval: boolean;
  auto_publish: boolean;
  publish_mode: "draft" | "publish" | string;
  last_published_at: string | null;
  last_published_id: number | null;
  last_published_title: string | null;
  next_allowed_at: string | null;
  can_publish_now: boolean;
  seconds_remaining: number;
  can_auto_publish: boolean;
  /** posts that went out inside the current cadence window (counts toward max_posts_per_cadence) */
  posts_in_window?: number;
  /** the site refuses publishes over the cap (settings.enforce_cadence) */
  enforced?: boolean;
}

/** GET /sites/{slug}/health — ledger + WP config + live probes + cadence (spec §5.6). */
export interface SiteHealth {
  site: string;
  ok: boolean;
  ledger: { briefable: number; published: number };
  wp_configured: boolean;
  base_url: string;
  checks: string[];
  critical: string[];
  cadence?: SiteCadenceStatus;
}

/** GET /search-console — per-site GSC connectivity (one sites.list call). */
export interface SearchConsoleSiteStatus {
  slug: string;
  base_url: string;
  property: string;
  /** tri-state: true = property visible to the SA, false = not shared,
      null = the check itself couldn't run (reason explains). */
  connected: boolean | null;
  permission_level?: string;
  reason?: string;
  metrics_28d?: {
    clicks: number;
    impressions: number;
    ctr: number;
    position: number;
  };
}

/** Engine-wide settings (GET /platform/settings). Secrets are never included, only whether one is set and from where. */
export interface PlatformSettingsView {
  fields: Record<string, { kind: string; source: "console" | "environment" | "unset"; set: boolean; value?: string }>;
  /** True when the engine encrypts saved secrets (it has a SECRETS_KEY). */
  encrypted: boolean;
}

export interface SpendSummary {
  site_slug: string;
  wtd_usd: number;
  mtd_usd: number;
  total_usd: number;
  wtd_formatted: string;
  mtd_formatted: string;
  total_formatted: string;
  /** Present for a single site: spend vs its cap, and plan usage vs its limits. */
  budget?: { cap_usd: number | null; mtd_usd: number; remaining_usd: number | null; exceeded: boolean };
  usage?: {
    articles_used: number;
    articles_limit: number | null;
    articles_remaining: number | null;
    articles_exceeded: boolean;
    requests_per_minute: number | null;
  };
}

export interface SearchConsoleView {
  sites: SearchConsoleSiteStatus[];
  service_account_email: string;
  credentials: boolean;
  properties_visible: number | null;
  visible: { site_url: string; permission_level: string }[];
}

/** What is known about a topic, already in words ("100 to 1,000 (Google Keyword Planner, PK, 3 Dec 2026)"). */
export interface TopicEvidence {
  volume: string;
  difficulty: string;
  trend: string;
  impressions: string;
  reason: string;
  by: string;
  proof: { what: string; url?: string }[];
  page_type?: { verdict: "fits" | "mixed" | "mismatch" | "unknown"; reason: string };
  score: { total: number; parts: Record<string, { points: number; basis: string; reason: string }> } | null;
  unknown: string[];
}

/** GET /articles/{id}/material: the owner's three questions and the transcripts on file. */
export interface ArticleMaterial {
  /** `why` is set when a failed check asks the question. */
  questions: { question: string; answer: string; why?: "claim" | "short" }[];
  sources: { id: string; kind: string; owner: string; url?: string; title?: string; words: number }[];
}

/** GET /sites/{slug}/ideas */
export interface TopicIdeas {
  state: "ready" | "unavailable";
  why?: string;
  new: { query: string; impressions: number; position: number }[];
  improve: { query: string; page: string; impressions: number; position: number; why: "question" | "close" }[];
}

/** POST /sites/{slug}/ideas/search */
export interface WebIdeas {
  questions: { query: string; url: string }[];
  pages: { title: string; url: string }[];
}

/** GET /sites/{slug}/after-publishing */
export interface AfterPublishing {
  published: number;
  checked_at: string | null;
  missing: { id: number; title: string; url: string; code: number | null }[];
  not_indexed: { id: number; title: string; url: string; coverage: string }[];
  falling: { id: number; title: string; url: string; why: string }[];
  links: { source_id: number; source_title: string; target_id: number; target_title: string; target_url: string; phrase: string; context: string }[];
  notes: string[];
  author: { name: string; url: string; job_title: string } | null;
}

export interface QueueRow {
  id: number;
  keyword: string;
  status: string;
  intent: string;
  volume: number;
  difficulty: number;
  priority_score: number;
  cluster_id: string;
  target_url: string;
  subject: string;
  added_at: string | null;
  /** Absent on an older engine. */
  evidence?: TopicEvidence;
  pinned?: boolean;
  decision?: { decision: string; reason?: string; by?: string; at?: string } | null;
}

export interface QueueView {
  site: string;
  counts: Record<string, number>;
  queue: QueueRow[];
  count: number;
}

export interface BriefPeek {
  keyword?: string;
  intent?: string;
  status?: string;
  priority_score?: number;
  research_snapshot?: Record<string, unknown>;
  hint?: string;
  error?: string;
}

export interface ArticleListItem {
  id: number;
  site_id: number;
  site_slug: string;
  title: string;
  slug: string;
  status: string;
  /** Published articles only: whether the post really is on the site (see lib/article-delivery.ts). */
  delivery?: "" | "live" | "draft" | "failed";
  created_at: string | null;
  published_at: string | null;
  cost_usd: number | null;
  quality?: number | null;
  word_count?: number | null;
  summary?: string;
  /** Where its review stands; absent on an older engine. */
  review?: Pick<ReviewRaw, "state" | "verdict" | "required">;
  /** staged image count (meta.images) — the Media page detail-fetches only
      articles with art; 0/undefined mean none. */
  images?: number;
}

export interface ArticleList {
  articles: ArticleListItem[];
  count: number;
  total: number;
  limit: number;
  offset: number;
}

export interface ArticleStats {
  site_slug: string;
  range_days: number;
  total: number;
  by_status: Record<string, number>;
  by_delivery?: { live: number; draft: number; failed: number };
  scored: number;
  avg_quality: number | null;
  quality_pass_rate: number | null;
  words_total: number;
  in_range: { created: number; published: number };
  cost: { total_usd: number; per_kind: Record<string, number>; per_1k_words_usd: number | null };
  published_per_day: { date: string; created: number }[];
  sites: { slug: string; articles: number; published: number; wp_drafts?: number; not_sent?: number; approved: number; review?: number; quality_avg: number | null; words: number }[];
}

/** research_data worksheet row (GET /sites/{slug}/research). */
export interface ResearchItem {
  id: number;
  keyword: string;
  status: string;
  intent: string;
  volume: number;
  difficulty: number;
  subject: string;
  summary: string;
  primary_keyword: string;
  secondary_keywords: string;
  generated: boolean;
  added_at: string | null;
}

export interface ResearchView {
  site: string;
  research: ResearchItem[];
  count: number;
}

/** content_briefs worksheet row (GET /sites/{slug}/briefs). */
export interface BriefItem {
  id: number;
  /** Set for a brief typed under New article: the article that waits to be written. */
  article_id?: number;
  keyword: string;
  status: string;
  intent: string;
  brief: string;
  faqs: string;
  sources: string;
  summary: string;
  secondary_keywords: string;
}

export interface BriefsView {
  site: string;
  briefs: BriefItem[];
  count: number;
}

/** audit_log row (GET /logs). */
export interface LogEntry {
  id: number;
  action: string;
  article_id: number | null;
  payload: Record<string, unknown>;
  created_at: string | null;
}

export interface CostEntry {
  id: number;
  article_id: number;
  kind: string;
  amount_usd: number;
  detail: Record<string, unknown>;
  created_at: string | null;
}

export interface LogsView {
  audit: LogEntry[];
  costs: CostEntry[];
  kind: string;
  count: number;
}

/** What happened to a published article: `url` is where visitors read it, "" until it is live. */
export interface ArticleDelivery {
  state: "" | "live" | "draft" | "failed";
  error: string;
  wp_status: string;
  url: string;
  edit_url: string;
  published_at: string | null;
}

export interface ArticleDetail {
  id: number;
  site_id: number;
  title: string;
  slug: string;
  status: string;
  scores: Record<string, unknown>;
  review?: ReviewRaw;
  /** What an assistant left for the owner to read before approving. */
  handover?: Handover | null;
  cost_usd: number | null;
  keyword_id: number | null;
  markdown?: string;
  html?: string;
  meta?: Record<string, unknown>;
  /* Delivery-payload fields (custom_site.build_delivery_payload) that ride
     along on GET /articles/{id}/content — the SEO & meta tab's data. */
  url?: string;
  delivery?: ArticleDelivery;
  excerpt?: string;
  date_published?: string | null;
  date_modified?: string | null;
  seo?: {
    title?: string;
    description?: string;
    focus_keyword?: string;
    tldr?: string;
  };
  schema?: {
    article?: Record<string, unknown> | null;
    faq?: Record<string, unknown> | null;
  };
}

/** GET /wp/posts/{id} — live post readback (WordPress context=edit raw
    content). Used by the article detail "live post vs local" pane. */
export interface WpPostReadback {
  id: number;
  slug: string;
  status: string;
  title: string;
  content_raw: string;
  excerpt: string;
  url: string;
  modified: string;
  featured_media: number;
  categories: number[];
  tags: number[];
  meta: Record<string, unknown>;
}

/** A named engine from GET /engines. Secrets are never included, only whether one is set. */
export interface EngineProfile {
  slug: string;
  name: string;
  kind: "own-keys" | "saas";
  settings: {
    ai?: { gemini_base_url?: string };
    limits?: { articles_per_month?: number | string; requests_per_minute?: number | string };
    budget?: { monthly_usd?: number | string };
    services?: { cloudflare_account_id?: string };
  };
  /** `ai_gemini_api_key`, and `services_<name>` for each of the engine's own shared-service keys. */
  secrets_set: Record<string, boolean | undefined>;
  sites: { slug: string; name: string }[];
}
export interface EngineList {
  engines: EngineProfile[];
  encrypted: boolean;
}

/** GET /articles/{id}/run: the background "write this article" run, saved on the article. */
export interface ArticleRun {
  state: "queued" | "writing" | "images" | "done" | "failed";
  started_at?: string;
  updated_at?: string;
  finished_at?: string;
  /** Plain-language reason and what to do about it, when `state` is "failed". */
  error?: string;
  next?: string;
  /** e.g. "ai_not_configured" | "ai_key_rejected" | "ai_quota" | "existing_page" | "interrupted" */
  code?: string;
  /** The draft is fine but its images could not be prepared. */
  image_error?: string;
}
export interface ArticleRunView {
  id: number;
  status: string;
  has_content: boolean;
  run: ArticleRun | null;
}

/** POST /briefs/parse: what the engine read out of a pasted brief (every field optional). */
export interface ParsedBrief {
  title?: string;
  keyword?: string;
  secondary_keywords?: string;
  related?: string[];
  reader?: string;
  goal?: string;
  slug?: string;
  internal_links?: string[];
  faq_count?: number;
  tags?: string[];
  owner_evidence?: string;
  /** Names of the labels it recognised. */
  found?: string[];
}

/** GET /sites/{slug}/setup: what a site still needs, in order. */
export interface SiteSetup {
  site: string;
  site_type: string;
  steps: { key: "connect" | "ai" | "search" | "voice" | "images" | "automation" | "first_article"; required: boolean; done: boolean }[];
  ai: { gemini: "" | "site" | "engine" | "shared"; openrouter: boolean; ready: boolean };
  /** Which picture services are connected (they belong to the engine). Missing on an older engine. */
  pictures?: PictureServices;
  /** True = Autopilot still waits for a person to approve each post. */
  person_approves: boolean;
  /** Every required step except the first article is done. */
  ready: boolean;
}

/** POST /sites/{slug}/image-preview: one test picture, not saved anywhere. */
export interface ImagePreview {
  image: string;
  title: string;
  model: string;
  background: string;
  width: number;
  height: number;
  left_today: number;
}

/** POST /sites/{slug}/test-ai */
export interface AiTestResult {
  ok: boolean;
  message: string;
  checks: { provider: string; ok: boolean; message: string }[];
}
