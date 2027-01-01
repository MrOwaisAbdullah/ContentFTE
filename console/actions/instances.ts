"use server";

import { cookies } from "next/headers";
import { revalidatePath } from "next/cache";
import { redirect } from "@/lib/flash-redirect";
import { engine, engineUnredacted, clearEngineCache, EngineError, type AiTestResult, type ImagePreview, type SiteList } from "@/lib/engine";
import { KEY_SCOPES } from "@/lib/key-scopes";
import { requireOperator, requireRole } from "@/lib/guard";
import { currentUser, requireSession } from "@/lib/session";
import { roleAllows } from "@/lib/users";
import { removeInstance, saveInstance, setCurrentInstance } from "@/lib/instances";
import {
  SECRET_SETTINGS,
  TEXT_SETTINGS,
  parseEngineType,
} from "@/lib/engine-presets";
import { automationSettings, parseAutomation } from "@/lib/automation";
import { imageLookSettings } from "@/lib/image-look";
import { SITE_COOKIE } from "@/lib/site-memory";
import { siteAddress } from "@/lib/site-id";
import { isStepKey, setupStepHref } from "@/app/(console)/sites/[slug]/setup-steps";
import { parseTab, type TabKey } from "@/app/(console)/sites/[slug]/settings-tabs";
import {
  SECRET_FIELDS,
  formBool,
  formEnum,
  formInt,
  formMoney,
  formText,
  mergeGroup,
  type Json,
} from "@/lib/site-secrets";

function errorOf(e: unknown): string {
  return e instanceof EngineError ? e.message : `unexpected error: ${String(e)}`;
}

/**
 * NOTE on redirects: `redirect()` works by throwing NEXT_REDIRECT. Calling it
 * inside a `try` whose `catch` redirects again swallows the success redirect
 * and shows a bogus error (plan CON-01). Every action below computes the
 * destination inside `try`/`catch`, then redirects exactly once afterwards.
 */

const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,62}$/;
const CADENCES = ["daily", "every_2_days", "twice_a_week", "weekly", "biweekly", "monthly", "manual"] as const;
const PUBLISH_MODES = ["draft", "publish", "auto"] as const;
const IMAGE_PREFS = ["stock_first", "ai_first", "stock_only"] as const;

function isHttpUrl(v: string): boolean {
  try {
    const u = new URL(v);
    return u.protocol === "http:" || u.protocol === "https:";
  } catch {
    return false;
  }
}

export async function switchInstanceAction(formData: FormData) {
  await requireSession();
  const name = String(formData.get("instance") || "");
  const ok = await setCurrentInstance(name);
  if (!ok) redirect("/?err=" + encodeURIComponent(`unknown instance: ${name}`));
  (await cookies()).delete(SITE_COOKIE); // the other engine has its own sites
  clearEngineCache();
  revalidatePath("/", "layout");
  redirect("/");
}

export async function saveInstanceAction(formData: FormData) {
  await requireRole("owner", "/engine");
  const name = String(formData.get("name") || "").trim();
  let target = `/engine?saved=${encodeURIComponent(name)}`;
  try {
    await saveInstance({
      name,
      baseUrl: String(formData.get("base_url") || ""),
      apiKey: String(formData.get("api_key") || ""),
    });
    clearEngineCache();
    revalidatePath("/", "layout");
  } catch (e) {
    target = "/engine?err=" + encodeURIComponent(e instanceof Error ? e.message : String(e));
  }
  redirect(target);
}

export async function removeInstanceAction(formData: FormData) {
  await requireRole("owner", "/engine");
  const name = String(formData.get("name") || "");
  let target = `/engine?removed=${encodeURIComponent(name)}`;
  try {
    await removeInstance(name);
    clearEngineCache();
    revalidatePath("/", "layout");
  } catch (e) {
    target = "/engine?err=" + encodeURIComponent(e instanceof Error ? e.message : String(e));
  }
  redirect(target);
}

export interface NewSiteState {
  err?: string;
}

/** Add a site, then open its guided setup. A problem is returned, so the form keeps what was typed. */
export async function createSiteAction(_previous: NewSiteState, formData: FormData): Promise<NewSiteState> {
  await requireOperator(formData);
  const slug = String(formData.get("slug") || "").trim();
  const name = String(formData.get("name") || "").trim() || slug;
  const site_type = formEnum(formData, "site_type", ["wordpress", "custom"] as const) ?? "wordpress";
  const base_url = siteAddress(String(formData.get("base_url") || ""));
  const engine_slug = formText(formData, "engine_slug");
  // A headless site: the address typed first is where WordPress runs, and visitors read another one.
  const split = site_type === "wordpress" && formData.get("split_address") === "1";
  const visitorUrl = split ? siteAddress(String(formData.get("visitor_url") || "")) : "";

  if (split && (!visitorUrl || !isHttpUrl(visitorUrl))) return { err: "Enter the address your visitors use, for example mysite.com." };
  if (!base_url || !isHttpUrl(base_url)) return { err: "Enter the address of your site, for example mysite.com." };
  if (!slug) return { err: "Enter a name for the site." };
  if (!SLUG_RE.test(slug)) {
    return { err: "The short ID can only use lowercase letters, numbers and dashes (max 63), and starts with a letter or number." };
  }

  try {
    // The engine updates a site that already has this ID, which would silently change the other site's address.
    const existing = await engine<SiteList>("/sites");
    if ((existing.sites ?? []).some((s) => s.slug === slug)) {
      return { err: `You already have a site with the ID "${slug}". Change the name, or the short ID under More options.` };
    }
    await engine("/sites", {
      method: "POST",
      json: {
        slug,
        name,
        site_type,
        base_url: visitorUrl || base_url,
        settings: {
          ...(split ? { wp: { base_url } } : {}),
          posting_frequency: "every_2_days",
          max_posts_per_cadence: 1,
          // Drafts for review, saved as WordPress drafts: nothing goes live until someone acts.
          publish_mode: "draft",
          ...automationSettings("review"),
          ...(engine_slug ? { engine: { slug: engine_slug } } : {}),
        },
      },
    });
  } catch (e) {
    return { err: errorOf(e) };
  }
  clearEngineCache();
  revalidatePath("/sites");
  redirect(`/sites/${encodeURIComponent(slug)}/setup?step=connect&ok=${encodeURIComponent("Site added. Now connect it.")}`);
}

export interface WpTestResult {
  ok: boolean;
  user_id?: number;
  username?: string;
  roles?: string[];
  base_url?: string;
  message?: string;
  error?: string;
  status_code?: number;
  /** "typed" = tested the values in the form; "saved" = tested the stored credentials. */
  tested?: "typed" | "saved";
}

export async function testSiteConnectionAction(
  slug: string,
  wpConfig?: { base_url?: string; username?: string; app_password?: string },
): Promise<WpTestResult> {
  const who = await currentUser();
  if (!who) return { ok: false, error: "not signed in" };
  if (!roleAllows(who.role, "owner")) return { ok: false, error: "needs the owner role" };
  // The stored password never reaches the browser, so a blank password field
  // means "test what is saved" — send no overrides and let the engine resolve
  // the site's own credentials.
  const typed = Boolean(wpConfig?.app_password && wpConfig.app_password.trim());
  try {
    const res = await engine<WpTestResult>(`/sites/${encodeURIComponent(slug)}/test-connection`, {
      method: "POST",
      json: typed ? wpConfig : {},
      timeoutMs: 20_000,
    });
    return { ...res, tested: typed ? "typed" : "saved" };
  } catch (e) {
    return { ok: false, error: errorOf(e), tested: typed ? "typed" : "saved" };
  }
}

export interface AiTestView extends AiTestResult {
  /** "typed" = tested the key in the form; "saved" = tested what is stored. */
  tested?: "typed" | "saved";
}

export interface DeliveryTestResult {
  ok: boolean;
  message?: string;
  error?: string;
}

/** Send a test message to a site that is not WordPress. Blank fields test what is saved. */
export async function testSiteDeliveryAction(slug: string, webhookUrl = "", secret = ""): Promise<DeliveryTestResult> {
  const who = await currentUser();
  if (!who) return { ok: false, error: "not signed in" };
  if (!roleAllows(who.role, "owner")) return { ok: false, error: "needs the owner role" };
  if (!SLUG_RE.test(slug)) return { ok: false, error: "invalid site" };
  try {
    return await engine<DeliveryTestResult>(`/sites/${encodeURIComponent(slug)}/test-delivery`, {
      method: "POST",
      json: { webhook_url: webhookUrl.trim(), secret: secret.trim() },
      timeoutMs: 20_000,
    });
  } catch (e) {
    return { ok: false, error: errorOf(e) };
  }
}

/** Ask the site's AI providers whether they accept its keys. A blank key tests what is saved; no tokens are spent. */
export async function testSiteAiAction(slug: string, typedKey?: string): Promise<AiTestView> {
  const fail = (message: string): AiTestView => ({ ok: false, message, checks: [] });
  const who = await currentUser();
  if (!who) return fail("not signed in");
  if (!roleAllows(who.role, "owner")) return fail("needs the owner role");
  if (!SLUG_RE.test(slug)) return fail("invalid site");
  const key = (typedKey ?? "").trim();
  const tested = key ? "typed" : "saved";
  try {
    const res = await engine<AiTestResult>(`/sites/${encodeURIComponent(slug)}/test-ai`, {
      method: "POST",
      json: key ? { gemini_api_key: key } : {},
      timeoutMs: 30_000,
    });
    return { ...res, tested };
  } catch (e) {
    return { ...fail(errorOf(e)), tested };
  }
}

/** The site's settings page, on one tab, with a flash message. */
function settingsUrl(slug: string, tab: TabKey | undefined, kind: "ok" | "err", msg: string): string {
  return `/sites/${encodeURIComponent(slug)}/settings?${tab ? `tab=${tab}&` : ""}${kind}=${encodeURIComponent(msg)}`;
}

/** Why the connection just saved in the setup does not work; "" when it does, or when it could not be asked. */
async function refusedAfterSave(slug: string, step: string, groups: Set<string>, settings: Json): Promise<string> {
  const site = `/sites/${encodeURIComponent(slug)}`;
  const post = { method: "POST", json: {}, timeoutMs: 30_000 } as const;
  try {
    if (step === "connect" && groups.has("wp") && settings.wp) {
      const res = await engine<WpTestResult>(`${site}/test-connection`, post);
      return res.ok ? "" : res.error || "WordPress did not answer.";
    }
    if (step === "connect" && groups.has("delivery")) {
      const res = await engine<DeliveryTestResult>(`${site}/test-delivery`, post);
      return res.ok ? "" : res.error || "Your website did not answer.";
    }
    if (step === "ai" && groups.has("ai") && (settings.ai as Json | undefined)?.gemini_api_key) {
      const res = await engine<AiTestResult>(`${site}/test-ai`, post);
      // A used-up quota or a slow provider is not a wrong key.
      return (res.checks ?? []).find((c) => !c.ok && c.message.includes("refused"))?.message ?? "";
    }
  } catch {
    return "";
  }
  return "";
}

export async function updateSiteSettingsAction(formData: FormData) {
  await requireOperator(formData);
  const slug = String(formData.get("slug") || "").trim();
  const tab = parseTab(formData.get("tab"));
  // The guided setup moves to its next step after a save, and stays on the same one after a problem.
  const step = formData.get("setup_step");
  const nextStep = formData.get("setup_next");
  const back = (kind: "ok" | "err", msg: string) =>
    isStepKey(step) && isStepKey(nextStep)
      ? `${setupStepHref(slug, kind === "ok" ? nextStep : step)}&${kind}=${encodeURIComponent(kind === "ok" ? "Saved." : msg)}`
      : settingsUrl(slug, tab, kind, msg);
  if (!slug) {
    redirect("/sites?err=" + encodeURIComponent("slug is required"));
  }

  // Only the groups the form actually submitted are touched (the form lists
  // them in `_groups`). Anything else keeps its stored value — previously a
  // save from one tab overwrote every other tab with defaults/blanks.
  const groups = new Set(String(formData.get("_groups") || "").split(/\s+/).filter(Boolean));
  const clearFlags = new Set(formData.getAll("clear_secret").map(String));

  const name = formText(formData, "name");
  const site_type = formText(formData, "site_type");
  const base_url = formText(formData, "base_url");
  if (base_url && !isHttpUrl(base_url)) redirect(back("err", "The site address must start with http:// or https://"));
  const wpBase = formText(formData, "wp_base_url");
  if (wpBase && !isHttpUrl(wpBase)) redirect(back("err", "WordPress base URL must be an http(s) URL"));
  const webhook = formText(formData, "discord_webhook_url");
  if (webhook && !isHttpUrl(webhook)) redirect(back("err", "Discord webhook must be an https URL"));
  const deliveryUrl = formText(formData, "delivery_webhook_url");
  if (deliveryUrl && !/^https:\/\//i.test(deliveryUrl)) {
    redirect(back("err", "The address that receives posts must start with https://"));
  }
  const aiRouter = formText(formData, "ai_gemini_base_url");
  if (formText(formData, "ai_mode") === "own" && aiRouter && !isHttpUrl(aiRouter)) {
    redirect(back("err", "The router address must be an http(s) URL"));
  }

  let target: string;
  try {
    // Unredacted read, used only to merge — never returned to the client.
    const list = await engineUnredacted<SiteList>("/sites");
    const current = (list.sites ?? []).find((s) => s.slug === slug);
    if (!current) {
      redirect(back("err", `site '${slug}' not found on this instance`));
    }
    const cur = (current.settings ?? {}) as Json;
    const clearOf = (group: string) =>
      SECRET_FIELDS.filter((f) => f.group === group && clearFlags.has(f.flag)).map((f) => f.key);
    const secretsOf = (group: string) => SECRET_FIELDS.filter((f) => f.group === group).map((f) => f.key);

    const settings: Json = {};

    if (groups.has("cadence")) {
      const set = (k: string, v: unknown) => {
        if (v !== undefined) settings[k] = v;
      };
      set("posting_frequency", formEnum(formData, "posting_frequency", CADENCES));
      set("max_posts_per_cadence", formInt(formData, "max_posts_per_cadence", 1, 50));
      const level = parseAutomation(formData.get("automation"));
      if (level) {
        // The one automation choice writes scheduler.enabled + require_approval + auto_publish together.
        const a = automationSettings(level);
        set("require_approval", a.require_approval);
        set("auto_publish", a.auto_publish);
        settings.scheduler = a.scheduler;
      } else {
        // Older clients still post the two switches separately.
        set("require_approval", formBool(formData, "require_approval", true));
        set("auto_publish", formBool(formData, "auto_publish", true));
      }
      set("enforce_cadence", formBool(formData, "enforce_cadence", true));
      set("publish_mode", formEnum(formData, "publish_mode", PUBLISH_MODES));
      // Who approves under Autopilot. Only written when the choice was on the form; the group's other keys stay.
      const approves = formEnum(formData, "person_approves", ["1", "0"] as const);
      if (level === "autopilot" && approves) {
        settings.content_rules = mergeGroup(cur.content_rules, { person_approves: approves === "1" });
      }
    }

    if (groups.has("wp")) {
      const wpIn = {
        base_url: wpBase || undefined,
        username: formText(formData, "wp_username"),
        app_password: formText(formData, "wp_app_password"),
      };
      // The engine uses settings.wp INSTEAD of the process WP_* env as soon as
      // it has a base_url, so never create the group from a pre-filled base URL
      // alone — that would silently disable env credentials on isolated
      // instances. Write it only once real credentials exist or are submitted.
      const curWp = (cur.wp ?? {}) as Json;
      const hasCreds = Boolean(
        wpIn.username ||
          wpIn.app_password ||
          curWp.username ||
          curWp.app_password ||
          current.secrets_set?.wp_app_password, // the engine redacts: the flag is all we can see
      );
      if (hasCreds) {
        settings.wp = mergeGroup(cur.wp, wpIn, {
          // blank username/password = "keep what is stored"
          secrets: [...secretsOf("wp"), "username"],
          clear: clearOf("wp"),
        });
      }
    }

    if (groups.has("delivery")) {
      settings.delivery = mergeGroup(
        cur.delivery,
        { webhook_url: deliveryUrl, secret: formText(formData, "delivery_secret") },
        { secrets: secretsOf("delivery"), clear: clearOf("delivery") },
      );
    }

    if (groups.has("image")) {
      settings.image = mergeGroup(cur.image, {
        image_preference: formEnum(formData, "image_preference", IMAGE_PREFS),
        stock_relevancy_threshold: formInt(formData, "stock_relevancy_threshold", 0, 100),
        vlm_model: formText(formData, "vlm_model")?.slice(0, 200) || undefined,
        max_revisions: formInt(formData, "max_revisions", 0, 10),
        ...imageLookSettings(formData),
      });
    }

    if (groups.has("content")) {
      settings.content = mergeGroup(cur.content, {
        min_words: formInt(formData, "min_words", 300, 10_000),
        brand_voice_prompt: formText(formData, "brand_voice_prompt")?.slice(0, 4000),
        generate_faqs: formBool(formData, "generate_faqs", true),
      });
      if (formData.has("business_fields")) {
        // One service per line: "Name | address". A line with only an address is kept, without a name.
        settings.offers = String(formData.get("offers") ?? "")
          .split("\n")
          .map((line) => {
            const [first = "", ...rest] = line.split("|").map((part) => part.trim());
            return rest.length ? { name: first, url: rest.join("|") } : { name: "", url: first };
          })
          .filter((o) => /^https?:\/\//i.test(o.url))
          .slice(0, 30);
        settings.content_rules = mergeGroup((settings.content_rules ?? cur.content_rules) as Record<string, unknown>, {
          client_site: formData.has("client_site"),
        });
        settings.seo = mergeGroup((settings.seo ?? cur.seo) as Json, {
          location_code: Number(formData.get("location_code")) || null,
          language_code: formText(formData, "language_code") || null,
        });
        const identity = (cur.identity ?? {}) as Json;
        settings.identity = mergeGroup(identity, {
          author: mergeGroup(identity.author as Json, {
            name: formText(formData, "author_name"),
            job_title: formText(formData, "author_job_title"),
            url: formText(formData, "author_url"),
          }),
          publisher: mergeGroup(identity.publisher as Json, {
            name: formText(formData, "publisher_name") || undefined,
            logo_url: formText(formData, "publisher_logo_url"),
          }),
        });
      }
      const domains = formText(formData, "allowed_domains");
      if (domains !== undefined) {
        // Built on what this save already wrote to the group (who approves), so neither choice undoes the other.
        settings.content_rules = mergeGroup((settings.content_rules ?? cur.content_rules) as Record<string, unknown>, {
          allowed_domains: domains.split(/[\s,]+/).filter(Boolean).slice(0, 100),
        });
      }
    }

    if (groups.has("budget")) {
      // A number is the cap (0 = no cap); a submitted-but-blank field removes the site's own cap, so the engine's
      // default applies again (SITE_DEFAULT_MONTHLY_USD on a shared engine). The engine refuses paid operations
      // (generation, images) for this site once month-to-date spend reaches the cap.
      const cap = formMoney(formData, "budget_monthly_usd", 0, 100_000);
      settings.budget = mergeGroup(cur.budget, {
        monthly_usd: cap ?? (formText(formData, "budget_monthly_usd") === "" ? null : undefined),
      });
    }

    if (groups.has("limits")) {
      // Same convention as the spend cap: a number is the limit (0 = unlimited), blank = back to the engine default.
      const blankIsDefault = (name: string, n: number | undefined) =>
        n ?? (formText(formData, name) === "" ? null : undefined);
      settings.limits = mergeGroup(cur.limits, {
        articles_per_month: blankIsDefault(
          "limit_articles_per_month",
          formInt(formData, "limit_articles_per_month", 0, 100_000),
        ),
        requests_per_minute: blankIsDefault(
          "limit_requests_per_minute",
          formInt(formData, "limit_requests_per_minute", 0, 100_000),
        ),
      });
    }

    if (groups.has("engine")) {
      const slug = formText(formData, "engine_slug");
      settings.engine = mergeGroup(cur.engine, { slug: slug || null });
    }

    if (groups.has("ai")) {
      const mode = formText(formData, "ai_mode");
      if (mode === "pooled") {
        // Back to the engine's shared key: forget this site's router and keys.
        settings.ai = mergeGroup(cur.ai, { gemini_base_url: null }, { clear: ["gemini_api_key", "router_token"] });
      } else if (mode === "own") {
        const router = formText(formData, "ai_gemini_base_url");
        settings.ai = mergeGroup(
          cur.ai,
          {
            gemini_base_url: router || null,
            router_token: formText(formData, "ai_router_token"),
            gemini_api_key: formText(formData, "ai_gemini_api_key"),
          },
          { secrets: secretsOf("ai"), clear: clearOf("ai") },
        );
      }
    }

    if (groups.has("indexing")) {
      settings.indexing = mergeGroup(
        cur.indexing,
        {
          auto_index_on_publish: formBool(formData, "auto_index_on_publish", true),
          indexnow_key: formText(formData, "indexnow_key"),
          bing_wmt_key: formText(formData, "bing_wmt_key"),
          search_console_property: formText(formData, "search_console_property"),
        },
        { secrets: secretsOf("indexing"), clear: clearOf("indexing") },
      );
      const gsc = formText(formData, "search_console_property");
      if (gsc) settings.search_console_site_url = gsc;
    }

    if (groups.has("notifications")) {
      settings.notifications = mergeGroup(
        cur.notifications,
        {
          discord_webhook_url: webhook,
          notify_on_draft: formBool(formData, "notify_on_draft", true),
          notify_on_approval_needed: formBool(formData, "notify_on_approval_needed", true),
          notify_on_publish: formBool(formData, "notify_on_publish", true),
        },
        { secrets: secretsOf("notifications"), clear: clearOf("notifications") },
      );
    }

    await engine("/sites", {
      method: "POST",
      json: {
        slug,
        name: name || undefined,
        site_type: site_type || undefined,
        base_url: base_url || undefined,
        settings,
      },
    });
    clearEngineCache();
    revalidatePath("/");
    revalidatePath("/sites");
    revalidatePath(`/sites/${encodeURIComponent(slug)}`);
    revalidatePath(`/sites/${encodeURIComponent(slug)}/settings`);
    // In the guided setup, a connection that is refused keeps the person on its step, with the reason.
    const refused = isStepKey(step) ? await refusedAfterSave(slug, step, groups, settings) : "";
    target = refused
      ? back("err", `Saved, but it does not work yet: ${refused} Fix it, or press Do this later.`)
      : back("ok", "Site settings saved.");
  } catch (e) {
    // redirect() above throws NEXT_REDIRECT — let it through untouched.
    if (isRedirect(e)) throw e;
    target = back("err", errorOf(e));
  }
  redirect(target);
}

/** One real test picture from the image settings on screen, saved or not. Nothing is stored. */
export async function previewImageAction(
  slug: string,
  title: string,
  fields: Record<string, string>,
): Promise<{ preview?: ImagePreview; err?: string }> {
  const who = await currentUser();
  if (!who || !roleAllows(who.role, "owner")) return { err: "Only an owner can make a test picture." };
  if (!SLUG_RE.test(slug)) return { err: "invalid site" };
  const fd = new FormData();
  for (const [key, value] of Object.entries(fields)) fd.set(key, String(value).slice(0, 2000));
  try {
    const preview = await engine<ImagePreview>(`/sites/${encodeURIComponent(slug)}/image-preview`, {
      method: "POST",
      json: { title: title.slice(0, 300), image: { ...imageLookSettings(fd), image_preference: formEnum(fd, "image_preference", IMAGE_PREFS) } },
    });
    return { preview };
  } catch (e) {
    return { err: errorOf(e) };
  }
}

export async function deleteSiteAction(formData: FormData) {
  await requireOperator(formData);
  const slug = String(formData.get("slug") || "").trim();
  if (!slug) {
    redirect("/sites?err=" + encodeURIComponent("slug is required to delete"));
  }
  let target = `/sites?deleted=${encodeURIComponent(slug)}`;
  try {
    await engine(`/sites/${encodeURIComponent(slug)}`, { method: "DELETE" });
    const store = await cookies();
    if (store.get(SITE_COOKIE)?.value === slug) store.delete(SITE_COOKIE);
    clearEngineCache();
    revalidatePath("/sites");
  } catch (e) {
    target = "/sites?err=" + encodeURIComponent(errorOf(e));
  }
  redirect(target);
}

function isRedirect(e: unknown): boolean {
  const digest = (e as { digest?: unknown } | null)?.digest;
  return typeof digest === "string" && digest.startsWith("NEXT_REDIRECT");
}

export interface KeyCreateResult {
  /** The plaintext key. Present exactly once, in the response to the create action. */
  key?: string;
  prefix?: string;
  label?: string;
  scopes?: string[];
  err?: string;
}

/**
 * Mint a per-site API key. Returns the plaintext to the calling client component (useActionState) —
 * deliberately NOT via a redirect/query string, which would put the secret in URLs, history and logs.
 */
export async function createSiteKeyAction(_prev: KeyCreateResult, formData: FormData): Promise<KeyCreateResult> {
  await requireOperator(formData);
  const slug = String(formData.get("slug") || "").trim();
  if (!SLUG_RE.test(slug)) return { err: "invalid site" };
  const scopes = formData.getAll("scopes").map(String).filter((s) => (KEY_SCOPES as readonly string[]).includes(s));
  if (scopes.length === 0) return { err: "choose at least one scope" };
  try {
    const res = await engine<{ key: string; prefix: string; label: string; scopes: string[] }>(
      `/sites/${encodeURIComponent(slug)}/keys`,
      { method: "POST", json: { label: String(formData.get("label") || "").trim().slice(0, 120), scopes } },
    );
    revalidatePath(`/sites/${encodeURIComponent(slug)}/settings`);
    return { key: res.key, prefix: res.prefix, label: res.label, scopes: res.scopes };
  } catch (e) {
    return { err: errorOf(e) };
  }
}

export async function revokeSiteKeyAction(formData: FormData) {
  await requireOperator(formData);
  const slug = String(formData.get("slug") || "").trim();
  const keyId = Number(formData.get("key_id"));
  const back = (kind: "ok" | "err", msg: string) => settingsUrl(slug, "keys", kind, msg);
  if (!SLUG_RE.test(slug) || !Number.isInteger(keyId) || keyId <= 0) redirect("/sites?err=invalid%20key");
  let target = back("ok", "API key revoked. It stopped working immediately.");
  try {
    await engine(`/sites/${encodeURIComponent(slug)}/keys/${keyId}`, { method: "DELETE" });
    revalidatePath(`/sites/${encodeURIComponent(slug)}/settings`);
  } catch (e) {
    target = back("err", errorOf(e));
  }
  redirect(target);
}

export interface AssistantKeyResult {
  /** The plaintext key. Present exactly once, in the response to the create action. */
  key?: string;
  err?: string;
}

/** A key for an outside assistant. Returned to the form like a site key, never through an address. */
export async function createAssistantKeyAction(_prev: AssistantKeyResult, formData: FormData): Promise<AssistantKeyResult> {
  await requireOperator(formData, "/engine");
  const site = String(formData.get("site_slug") || "").trim();
  if (site && !SLUG_RE.test(site)) return { err: "Choose a site from the list." };
  try {
    const res = await engine<{ key: string }>("/assistant-keys", {
      method: "POST",
      json: { label: String(formData.get("label") || "").trim().slice(0, 120), site_slug: site },
    });
    revalidatePath("/engine");
    return { key: res.key };
  } catch (e) {
    return { err: errorOf(e) };
  }
}

export async function revokeAssistantKeyAction(formData: FormData) {
  await requireOperator(formData, "/engine");
  const id = Number(formData.get("key_id"));
  if (!Number.isInteger(id) || id <= 0) redirect("/engine?err=" + encodeURIComponent("That key does not exist."));
  let target = "/engine?ok=" + encodeURIComponent("Key revoked. Every app that used it is disconnected.");
  try {
    await engine(`/assistant-keys/${id}`, { method: "DELETE" });
    revalidatePath("/engine");
  } catch (e) {
    target = "/engine?err=" + encodeURIComponent(errorOf(e));
  }
  redirect(target);
}

/**
 * Save the Engine settings page: the shared provider keys, the engine type and the default per-site limits. They go to
 * the engine (PUT /platform/settings), which stores secrets encrypted and applies them to the running engine. A blank
 * secret keeps the saved one; "Remove" clears it; a blank number or text field removes that setting.
 */
/** Services every engine shares (research, images, alerts). Each engine's own AI key and limits are saved per engine. */
export async function saveEngineSettingsAction(formData: FormData) {
  await requireOperator(formData, "/engine");
  const values: Record<string, string> = {};
  const clear: string[] = [];
  // Saved from the guided setup of a site: go back to the step it was saved from.
  const slug = String(formData.get("setup_slug") || "");
  const fromSetup = SLUG_RE.test(slug);
  const step = formData.get("setup_step") === "search" ? "search" : "images";
  const removing = new Set(formData.getAll("clear_setting").map(String));
  for (const f of SECRET_SETTINGS) {
    const v = formText(formData, f.name);
    if (removing.has(f.name)) clear.push(f.name);
    else if (v) values[f.name] = v;
  }
  for (const f of TEXT_SETTINGS) {
    const v = formText(formData, f.name);
    if (v === undefined) continue;
    // In the setup an empty field means "keep what is saved"; on the AI & engine page it removes the value.
    if (v === "" && fromSetup) continue;
    if (v === "") clear.push(f.name);
    else values[f.name] = v;
  }
  // Saving a password switches the paid numbers on; removing it goes back to the free sources.
  if (values.DATAFORSEO_PASSWORD) values.SEO_DATA_PROVIDER = "dataforseo";
  if (clear.includes("DATAFORSEO_PASSWORD")) clear.push("SEO_DATA_PROVIDER");
  // A list, not a box: choosing the default removes the saved choice.
  const judge = formText(formData, "JUDGE_MODEL");
  if (judge) values.JUDGE_MODEL = judge;
  else if (judge === "") clear.push("JUDGE_MODEL");
  // The Google key file for Search Console: a whole file, so it has its own form.
  const google = formText(formData, "SEARCH_CONSOLE_CREDENTIALS");
  if (removing.has("SEARCH_CONSOLE_CREDENTIALS")) clear.push("SEARCH_CONSOLE_CREDENTIALS");
  else if (google) values.SEARCH_CONSOLE_CREDENTIALS = google;
  const page = fromSetup ? `${setupStepHref(slug, step)}&` : "/engine?";
  let target: string;
  try {
    // `verify`: the engine asks each provider first and saves nothing when one says no.
    const now = await engine<{ fields?: Record<string, { set: boolean }>; notes?: string[] }>(`/platform/settings`, {
      method: "PUT",
      json: { values, clear, verify: true },
      timeoutMs: 30_000,
    });
    clearEngineCache();
    revalidatePath("/engine");
    const has = (name: string) => Boolean(now?.fields?.[name]?.set);
    // Half a Cloudflare connection makes no pictures, and nothing else on the page would say so.
    const lacks =
      has("CLOUDFLARE_ACCOUNT_ID") && !has("CLOUDFLARE_API_TOKEN") ? " Pictures still need the Cloudflare API token."
      : has("CLOUDFLARE_API_TOKEN") && !has("CLOUDFLARE_ACCOUNT_ID") ? " Pictures still need the Cloudflare account ID."
      : "";
    const notes = (now?.notes ?? []).map((n) => ` ${n}`).join("");
    target = `${page}ok=` + encodeURIComponent(`Saved. It applies within a few seconds.${lacks}${notes}`);
  } catch (e) {
    target = `${page}err=` + encodeURIComponent(errorOf(e));
  }
  redirect(target);
}

export async function createEngineAction(formData: FormData) {
  await requireOperator(formData, "/engine");
  const name = formText(formData, "engine_name") ?? "";
  const kind = parseEngineType(formData.get("engine_type"));
  if (!name) redirect("/engine?err=" + encodeURIComponent("Give the engine a name."));
  if (!kind) redirect("/engine?err=" + encodeURIComponent("Choose what kind of engine this is."));
  let target: string;
  try {
    await engine(`/engines`, { method: "POST", json: { name, kind } });
    clearEngineCache();
    revalidatePath("/engine");
    target = "/engine?ok=" + encodeURIComponent(`Engine "${name}" created. Add its key below, then assign sites to it.`);
  } catch (e) {
    target = "/engine?err=" + encodeURIComponent(errorOf(e));
  }
  redirect(target);
}

const blankToNull = (v: string | undefined) => (v === undefined || v === "" ? null : v);

export async function updateEngineAction(formData: FormData) {
  await requireOperator(formData, "/engine");
  const slug = formText(formData, "engine_slug") ?? "";
  const router = formText(formData, "gemini_base_url");
  if (router && !isHttpUrl(router)) redirect("/engine?err=" + encodeURIComponent("The router address must be an http(s) URL"));
  const num = (k: string) => {
    const v = formText(formData, k);
    return v === undefined || v === "" ? null : Number(v);
  };
  const ai: Record<string, unknown> = { gemini_base_url: blankToNull(router) };
  const key = formText(formData, "gemini_api_key");
  if (formData.get("clear_key") === "1") ai.gemini_api_key = null;
  else if (key) ai.gemini_api_key = key;
  // Only the groups on the form are sent: an own-keys engine has no AI or limit fields to clear.
  const settings: Record<string, unknown> = {};
  if (formData.has("gemini_base_url")) {
    settings.ai = ai;
    settings.limits = { articles_per_month: num("articles_per_month"), requests_per_minute: num("requests_per_minute") };
    settings.budget = { monthly_usd: num("monthly_usd") };
  }
  // This engine's own OpenRouter / Tavily / Cloudflare / Discord. Blank keeps the saved one; the box removes it;
  // a site on the engine falls back to the shared defaults for anything not set here.
  const services: Record<string, unknown> = {};
  for (const f of SECRET_SETTINGS) {
    const k = f.name.toLowerCase();
    const v = formText(formData, `svc_${k}`);
    if (formData.get(`clear_svc_${k}`) === "1") services[k] = null;
    else if (v) services[k] = v;
  }
  for (const f of TEXT_SETTINGS) {
    const k = f.name.toLowerCase();
    if (formData.has(`svc_${k}`)) services[k] = blankToNull(formText(formData, `svc_${k}`));
  }
  if (Object.keys(services).length) settings.services = services;
  let target: string;
  try {
    const out = await engine<{ notes?: string[] }>(`/engines/${encodeURIComponent(slug)}`, {
      method: "PUT",
      json: { settings, verify: true },
      timeoutMs: 30_000,
    });
    clearEngineCache();
    revalidatePath("/engine");
    const notes = (out?.notes ?? []).map((n) => ` ${n}`).join("");
    target = "/engine?ok=" + encodeURIComponent(`Engine saved. It applies to its sites within a few seconds.${notes}`);
  } catch (e) {
    target = "/engine?err=" + encodeURIComponent(errorOf(e));
  }
  redirect(target);
}

export async function deleteEngineAction(formData: FormData) {
  await requireOperator(formData, "/engine");
  const slug = formText(formData, "engine_slug") ?? "";
  let target: string;
  try {
    await engine(`/engines/${encodeURIComponent(slug)}`, { method: "DELETE" });
    clearEngineCache();
    revalidatePath("/engine");
    target = "/engine?ok=" + encodeURIComponent("Engine deleted.");
  } catch (e) {
    target = "/engine?err=" + encodeURIComponent(errorOf(e));
  }
  redirect(target);
}
