"use server";

// Deciding about topics and articles, one or many at once. These actions answer instead of redirecting, so a long list
// can go in parts and the page can say what happened to every item.

import { revalidatePath } from "next/cache";
import { clearEngineCache, engine, EngineError, type TopicIdeas, type WebIdeas } from "@/lib/engine";
import { cleanText, parseId, parseSlug } from "@/lib/action-input.ts";
import { cleanIds, REASON_MAX, type BulkAnswer } from "@/lib/bulk.ts";
import { currentInstance } from "@/lib/instances";
import { instanceMismatchMessage } from "@/lib/instance-guard";
import { currentUser } from "@/lib/session";
import { roleAllows, type Role } from "@/lib/users";

const TOPICS_MAX = 12_000;

const refused = (error: string): BulkAnswer => ({ done: 0, failed: 0, results: [], error });

/** Why this request may not run, or "". `instance` is the engine the page was showing: ids mean nothing on another one. */
async function blocked(need: Role, instance: string): Promise<string> {
  const who = await currentUser();
  if (!who) return "you are signed out. Sign in and try again";
  if (!roleAllows(who.role, need)) return `this needs the ${need} role`;
  return instanceMismatchMessage(instance, (await currentInstance()).name) ?? "";
}

async function send(path: string, json: Record<string, unknown>, pages: string[]): Promise<BulkAnswer> {
  try {
    const out = await engine<BulkAnswer>(path, { method: "POST", json });
    clearEngineCache();
    for (const page of ["/", ...pages]) revalidatePath(page);
    return { done: out.done, failed: out.failed, results: out.results };
  } catch (e) {
    return refused(e instanceof EngineError ? e.message.replace(/^\d{3}\s*/, "") : "the engine did not answer");
  }
}

const ARTICLE_PAGES = ["/articles", "/approvals", "/publish", "/articles/keywords"];
const TOPIC_PAGES = ["/articles/keywords", "/articles/research"];

export async function decideArticlesAction(
  instance: string,
  ids: number[],
  decision: "approve" | "send_back" | "reject" | "reopen",
  reason = "",
  keepTopic = false,
): Promise<BulkAnswer> {
  const why = await blocked("reviewer", instance);
  if (why) return refused(why);
  if (!["approve", "send_back", "reject", "reopen"].includes(decision)) return refused("unknown decision");
  return send(
    "/articles/decide",
    { ids: cleanIds(ids), decision, reason: cleanText(String(reason || ""), REASON_MAX), keep_topic: keepTopic === true },
    ARTICLE_PAGES,
  );
}

export async function deleteArticlesAction(instance: string, ids: number[]): Promise<BulkAnswer> {
  const why = await blocked("owner", instance);
  if (why) return refused(why);
  return send("/articles/delete", { ids: cleanIds(ids) }, ARTICLE_PAGES);
}

export async function decideTopicsAction(
  instance: string,
  site: string,
  ids: number[],
  decision: "approve" | "reject" | "later",
  reason = "",
): Promise<BulkAnswer> {
  const why = await blocked("reviewer", instance);
  const slug = parseSlug(site);
  if (why || !slug) return refused(why || "choose a site first");
  if (!["approve", "reject", "later"].includes(decision)) return refused("unknown decision");
  return send(`/sites/${slug}/topics/decide`, { ids: cleanIds(ids), decision, reason: cleanText(String(reason || ""), REASON_MAX) }, TOPIC_PAGES);
}

export async function deleteTopicsAction(instance: string, site: string, ids: number[]): Promise<BulkAnswer> {
  const why = await blocked("owner", instance);
  const slug = parseSlug(site);
  if (why || !slug) return refused(why || "choose a site first");
  return send(`/sites/${slug}/topics/delete`, { ids: cleanIds(ids) }, TOPIC_PAGES);
}

/** One topic per line. */
export async function addTopicsAction(instance: string, site: string, text: string, allowOverlap = false): Promise<BulkAnswer> {
  const why = await blocked("reviewer", instance);
  const slug = parseSlug(site);
  if (why || !slug) return refused(why || "choose a site first");
  const topics = cleanText(String(text || ""), TOPICS_MAX)
    .split(/\r?\n/)
    .map((line) => line.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, "").trim())
    .filter(Boolean);
  if (!topics.length) return refused("write one topic per line");
  return send(`/sites/${slug}/topics`, { topics, approve: true, allow_overlap: allowOverlap === true }, TOPIC_PAGES);
}

// Ideas are asked for when wanted: reading Search Console or searching the web can take a while.
async function idea<T>(site: string, instance: string, path: (slug: string) => string, json?: unknown): Promise<T | { error: string }> {
  const why = await blocked("reviewer", instance);
  const slug = parseSlug(site);
  if (why || !slug) return { error: why || "choose a site first" };
  try {
    return await engine<T>(path(slug), json ? { method: "POST", json, timeoutMs: 60_000 } : { timeoutMs: 60_000 });
  } catch (e) {
    return { error: e instanceof EngineError ? e.message.replace(/^\d{3}\s*/, "") : "The engine did not answer." };
  }
}

export async function topicIdeasAction(instance: string, site: string): Promise<TopicIdeas | { error: string }> {
  return idea<TopicIdeas>(site, instance, (slug) => `/sites/${slug}/ideas`);
}

export async function webIdeasAction(instance: string, site: string, subject: string): Promise<WebIdeas | { error: string }> {
  return idea<WebIdeas>(site, instance, (slug) => `/sites/${slug}/ideas/search`, { subject: cleanText(String(subject || ""), 200) });
}

export async function topicNumbersAction(instance: string, site: string): Promise<{ looked_up: number; note?: string } | { error: string }> {
  const why = await blocked("reviewer", instance);
  const slug = parseSlug(site);
  if (why || !slug) return { error: why || "choose a site first" };
  try {
    const res = await engine<{ looked_up: number; note?: string }>(`/sites/${slug}/numbers`, { method: "POST", json: {}, timeoutMs: 240_000 });
    clearEngineCache();
    for (const page of TOPIC_PAGES) revalidatePath(page);
    return res;
  } catch (e) {
    return { error: e instanceof EngineError ? e.message.replace(/^\d{3}\s*/, "") : "The engine did not answer." };
  }
}

export async function editTopicAction(
  instance: string,
  id: number,
  fields: { keyword: string; intent: string; reason: string },
): Promise<{ ok: true } | { ok: false; error: string }> {
  const why = await blocked("reviewer", instance);
  const n = parseId(String(id));
  if (why || n === null) return { ok: false, error: why || "unknown topic" };
  const clean = (v: unknown, max: number) => cleanText(String(v ?? ""), max);
  const keyword = clean(fields?.keyword, 200);
  if (keyword.length < 2) return { ok: false, error: "A topic needs at least two letters." };
  try {
    await engine(`/keywords/${n}`, { method: "PATCH", json: { keyword, intent: clean(fields?.intent, 40), reason: clean(fields?.reason, REASON_MAX) } });
  } catch (e) {
    return { ok: false, error: e instanceof EngineError ? e.message.replace(/^\d{3}\s*/, "") : "The engine did not answer." };
  }
  clearEngineCache();
  for (const page of TOPIC_PAGES) revalidatePath(page);
  return { ok: true };
}
