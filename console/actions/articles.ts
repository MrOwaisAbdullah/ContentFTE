"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "@/lib/flash-redirect";
import { engine, clearEngineCache, EngineError } from "@/lib/engine";
import type { ArticleRunView, ParsedBrief, SiteSetup } from "@/lib/engine";
import { plainPictureProblem, stageImagesMessage, type StageImagesResult } from "@/lib/image-result";
import { requireOperator } from "@/lib/guard";
import { currentUser } from "@/lib/session";
import { REASON_MAX, REASON_MIN, type BulkAnswer } from "@/lib/bulk.ts";
import { roleAllows, type Role } from "@/lib/users";
import { cleanText, parseId, parsePublishMode, parseReturnPath, parseSlug } from "@/lib/action-input.ts";

/* Engine limits for a pasted brief (sdk BriefText). */
const BRIEF_MAX = 12_000;
const EVIDENCE_MAX = 4_000;

/** Pasted text with browser CRLF line ends turned back into LF, so it counts the same as in the textarea. */
function pasted(formData: FormData, name: string, max: number): string {
  return cleanText(String(formData.get(name) || "").replace(/\r\n/g, "\n"), max);
}

async function signedInAs(need: Role): Promise<boolean> {
  const who = await currentUser();
  return !!who && roleAllows(who.role, need);
}

// The box on the article page that says what to do next; a step that is done brings the reader back to it.
const NEXT = "#next-action";

function back(articlesId?: number, err?: string): string {
  const base = articlesId ? `/articles/${articlesId}` : "/articles";
  return err ? `${base}?err=${encodeURIComponent(err)}` : base;
}

/** The article's Images tab, where the picture buttons are, with a message. */
function imagesTab(id: number, message: { ok?: string; err?: string }): string {
  const qs = new URLSearchParams({ tab: "media" });
  if (message.err) qs.set("err", message.err);
  else if (message.ok) qs.set("ok", message.ok);
  return `${back(id)}?${qs}`;
}

function errorOf(e: unknown): string {
  return e instanceof EngineError ? e.message : `unexpected error: ${String(e)}`;
}

/** Positive integer id from the form, else bounce back — never `/articles/NaN/...` (plan CON-10). */
function idOf(formData: FormData, fallback = "/articles"): number {
  const n = parseId(formData.get("id"));
  if (n === null) {
    redirect(`${fallback}?err=${encodeURIComponent("invalid id")}`);
  }
  return n;
}

/* Publishing from the Publish queue returns to the queue; anything else
   lands back on the article detail. Allowlist — never an open redirect. */
const PUBLISH_RETURN = { has: (v: string) => parseReturnPath(v) !== null };

type CreateResponse = {
  id: number;
  status: string;
  deduplicated?: boolean;
  brief_updated?: boolean;
  instant_triggered?: boolean;
  instant_error?: { error?: string; next?: string; code?: string };
};

/** Send a new topic to the engine. Returns where to go on success, or the reason it was not saved. */
async function sendArticle(formData: FormData): Promise<{ target: string } | { error: string }> {
  const keyword = String(formData.get("keyword") || "").trim();
  const title = String(formData.get("title") || "").trim();
  const site = String(formData.get("site") || "").trim();
  const text = pasted(formData, "brief", BRIEF_MAX);
  const evidence = pasted(formData, "owner_evidence", EVIDENCE_MAX);
  const instant = formData.get("instant") === "1" || formData.get("instant") === "true";

  if (!keyword && !text) return { error: "A keyword is required, or paste a brief." };
  if (!site) return { error: "Choose a site first. If there is none, add one on the Sites screen." };

  try {
    const brief: Record<string, unknown> = {};
    if (text) brief.operator_brief = text;
    if (title) brief.title = title;
    if (evidence) brief.owner_evidence = evidence;

    const res = await engine<CreateResponse>(`/articles`, {
      method: "POST",
      json: { site_slug: site, ...(keyword ? { keyword } : {}), brief, instant },
    });
    clearEngineCache();
    revalidatePath("/");
    revalidatePath("/articles");
    revalidatePath("/articles/keywords");

    const found = res.deduplicated
      ? res.brief_updated
        ? "This topic already had an article, so its brief was updated."
        : "This topic already had an article, so we opened it."
      : "Article saved.";
    const problem = res.instant_error;
    if (!problem) {
      const msg = instant && res.instant_triggered ? `${found} Writing has started.` : found;
      return { target: `/articles/${res.id}?ok=${encodeURIComponent(msg)}` };
    }
    // A missing or refused AI key is saved on the article, which shows it with a fix button. Say it once.
    if (problem.code?.startsWith("ai_")) return { target: `/articles/${res.id}?ok=${encodeURIComponent(found)}` };
    const why = `${found} Writing did not start: ${problem.error || "unknown reason"}`;
    return { target: `/articles/${res.id}?err=${encodeURIComponent(why)}` };
  } catch (e) {
    return { error: errorOf(e) };
  }
}

// "Add a keyword" on the Keywords tab: POST /articles binds the keyword row (§5.16 lineage), then we open the article.
export async function createArticleAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const res = await sendArticle(formData);
  // redirect() throws NEXT_REDIRECT, so it must not run inside a try (CON-01).
  redirect("target" in res ? res.target : `/articles/keywords?err=${encodeURIComponent(res.error)}`);
}

export type NewArticleState = {
  error: string;
  /** Counts attempts, so the form can re-apply the values after React resets it. */
  attempt: number;
};

// "New article" page (useActionState): a failure comes back as state, so the pasted text stays on screen.
export async function newArticleAction(prev: NewArticleState, formData: FormData): Promise<NewArticleState> {
  await requireOperator(formData, "/articles", "reviewer");
  const res = await sendArticle(formData);
  if ("target" in res) redirect(res.target);
  return { error: res.error, attempt: prev.attempt + 1 };
}

export async function parseBriefAction(
  text: string,
): Promise<{ ok: true; parsed: ParsedBrief } | { ok: false; error: string }> {
  if (!(await signedInAs("reviewer"))) return { ok: false, error: "You need the reviewer role for this." };
  const clean = cleanText(String(text || "").replace(/\r\n/g, "\n"), BRIEF_MAX);
  if (!clean) return { ok: true, parsed: {} };
  try {
    return { ok: true, parsed: await engine<ParsedBrief>(`/briefs/parse`, { method: "POST", json: { text: clean } }) };
  } catch (e) {
    return { ok: false, error: errorOf(e) };
  }
}

/** Whether the site has a working AI key and who approves its posts; null when we could not find out. */
export async function siteStateAction(slug: string): Promise<{ aiReady: boolean; personApproves: boolean } | null> {
  const site = parseSlug(slug);
  if (!site || !(await signedInAs("reviewer"))) return null;
  try {
    const setup = await engine<SiteSetup>(`/sites/${site}/setup`);
    return { aiReady: setup.ai.ready, personApproves: setup.person_approves };
  } catch {
    return null;
  }
}

export async function getArticleRunAction(id: number): Promise<ArticleRunView | null> {
  const n = parseId(id);
  if (n === null || !(await signedInAs("client"))) return null;
  try {
    return await engine<ArticleRunView>(`/articles/${n}/run`);
  } catch {
    return null;
  }
}

// The owner's part of an article: answers in their words, and transcripts. Each ends on the article with a message.
async function material(formData: FormData, send: (id: number) => Promise<unknown>, done: string) {
  const id = idOf(formData);
  let problem = "";
  try {
    await send(id);
  } catch (e) {
    problem = errorOf(e);
  }
  clearEngineCache();
  revalidatePath(back(id));
  redirect(problem ? back(id, problem) : `${back(id)}?ok=${encodeURIComponent(done)}`);
}

export async function saveAnswersAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const answers = [0, 1, 2]
    .map((i) => ({ question: pasted(formData, `question${i}`, 300), answer: pasted(formData, `answer${i}`, 4000) }))
    .filter((a) => a.question && a.answer);
  if (!answers.length) redirect(back(idOf(formData), "Write at least one answer first."));
  await material(formData, (id) => engine(`/articles/${id}/answers`, { method: "POST", json: { answers } }),
    "Answers saved. They are used the next time the article is written.");
}

export async function addSourceAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const json = {
    kind: "transcript",
    owner: String(formData.get("owner") || ""),
    url: pasted(formData, "url", 500),
    text: pasted(formData, "text", 120_000),
  };
  await material(formData, (id) => engine(`/articles/${id}/sources`, { method: "POST", json }),
    "Transcript saved. It is used the next time the article is written.");
}

export async function removeSourceAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const source = String(formData.get("source") || "").replace(/[^a-z0-9]/gi, "");
  await material(formData, (id) => engine(`/articles/${id}/sources/${source}`, { method: "DELETE" }), "Removed.");
}

export async function updateBriefAction(
  prev: NewArticleState,
  formData: FormData,
): Promise<NewArticleState> {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  const text = pasted(formData, "text", BRIEF_MAX);
  const owner_evidence = pasted(formData, "owner_evidence", EVIDENCE_MAX);
  const fail = (error: string) => ({ error, attempt: prev.attempt + 1 });
  if (!text) return fail("The brief is empty. Paste or type it first.");
  try {
    await engine(`/articles/${id}/brief`, { method: "PUT", json: { text, owner_evidence } });
  } catch (e) {
    return fail(errorOf(e));
  }
  clearEngineCache();
  revalidatePath(back(id));
  revalidatePath("/articles");
  redirect(`${back(id)}?ok=${encodeURIComponent("Brief saved.")}`);
}

export async function approveArticleAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  const approved = formData.get("approved") === "1";
  const from = String(formData.get("from") || "");
  const note = String(formData.get("note") || "");
  // Explicit, audited override of a failed quality gate (the engine records it).
  const force = approved && formData.get("force") === "1";
  const returnTo = from && PUBLISH_RETURN.has(from) ? from : back(id);
  try {
    await engine(`/articles/${id}/approve`, {
      method: "POST",
      json: { approved, note, force },
    });
  } catch (e) {
    // 409 = the quality gate refused. Queues can't show the reasons or offer the override,
    // so land on the article page, which does — never silently back on the queue.
    if (e instanceof EngineError && e.status === 409) {
      // The engine's own wording is for developers; the card on the article lists each point in plain words.
      const why = /quality gate/i.test(e.message)
        ? "Not approved yet. See Check before you approve."
        : e.message.replace(/^409\s*/, "");
      redirect(back(id, why));
    }
    redirect(from && PUBLISH_RETURN.has(from) ? `${from}?err=${encodeURIComponent(errorOf(e))}` : back(id, errorOf(e)));
  }
  clearEngineCache();
  revalidatePath("/");
  revalidatePath("/articles");
  revalidatePath("/approvals");
  revalidatePath("/publish");
  const msg = approved ? `Article #${id} approved.` : `Article #${id} sent to review.`;
  if (returnTo.includes("?")) {
    redirect(`${returnTo}&ok=${encodeURIComponent(msg)}`);
  } else {
    redirect(`${returnTo}?ok=${encodeURIComponent(msg)}${returnTo === back(id) ? NEXT : ""}`);
  }
}

const DECIDED = {
  send_back: "Sent back. Press Rewrite and the writer changes what you wrote.",
  reject: "Rejected. You can bring it back at any time.",
  reopen: "The article is back.",
} as const;

// One article, from its own page: send back or reject (both need a reason the writer can use), or bring it back.
export async function decideArticleAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  const decision = String(formData.get("decision") || "") as keyof typeof DECIDED;
  if (!Object.hasOwn(DECIDED, decision)) redirect(back(id, "Unknown decision."));
  const reason = pasted(formData, "reason", REASON_MAX);
  if (decision !== "reopen" && reason.length < REASON_MIN) redirect(back(id, "Say in a few words why. The writer reads it."));
  let problem = "";
  try {
    const out = await engine<BulkAnswer>("/articles/decide", {
      method: "POST",
      json: { ids: [id], decision, reason, keep_topic: formData.get("keep_topic") === "1" },
    });
    const item = out.results[0];
    if (!item?.ok) problem = `Nothing was changed: ${item?.problem || "the engine refused it"}.`;
  } catch (e) {
    problem = errorOf(e);
  }
  clearEngineCache();
  for (const page of ["/", "/articles", "/approvals", "/publish", "/articles/keywords"]) revalidatePath(page);
  redirect(problem ? back(id, problem) : `${back(id)}?ok=${encodeURIComponent(DECIDED[decision])}${NEXT}`);
}

export async function publishArticleAction(formData: FormData) {
  await requireOperator(formData);
  const id = idOf(formData);
  const mode = parsePublishMode(formData.get("mode"));
  const from = String(formData.get("from") || "");
  const queued = PUBLISH_RETURN.has(from);
  let refused = "";
  try {
    const out = await engine<{ wp?: { ok?: boolean; error?: string }; delivery?: { status?: string; message?: string; queued?: boolean } }>(`/articles/${id}/publish`, {
      method: "POST",
      json: { mode },
    });
    // The engine marks the article published even when WordPress refuses the post, so success has to be read here.
    if (out?.wp?.ok === false) refused = out.wp.error || "WordPress did not accept the post";
    else if (out?.delivery?.status === "error") {
      refused = `your website did not accept it (${out.delivery.message || "no answer"}).${
        out.delivery.queued ? " It is sent again automatically." : ""
      }`;
    }
  } catch (e) {
    redirect(queued ? `${from}?err=${encodeURIComponent(errorOf(e))}` : back(id, errorOf(e)));
  }
  clearEngineCache();
  revalidatePath("/");
  revalidatePath("/articles");
  revalidatePath("/publish");
  // Always to the article: it left the publish list, and the retry button is there.
  if (refused) redirect(back(id, `The article did not reach your site: ${refused}`) + NEXT);
  const msg = mode === "draft" ? `Article #${id} sent to your site as a draft.` : `Article #${id} published.`;
  if (queued) {
    redirect(`${from}?ok=${encodeURIComponent(msg)}`);
  }
  redirect(`${back(id)}?ok=${encodeURIComponent(msg)}${NEXT}`);
}

// Starts writing and images in the background and returns at once; the article page shows the progress.
export async function generateArticleAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  const regenerate = formData.get("regenerate") === "1";
  let problem = "";
  try {
    await engine(`/articles/${id}/run`, { method: "POST", json: { regenerate } });
  } catch (e) {
    problem = errorOf(e);
  }
  clearEngineCache();
  revalidatePath("/articles");
  revalidatePath(back(id));
  if (!problem) redirect(`${back(id)}?ok=${encodeURIComponent("Writing has started.")}${NEXT}`);
  // Some refusals (no AI key) are also saved on the article, which shows them in its own box: say it once.
  const saved = await engine<ArticleRunView>(`/articles/${id}/run`).catch(() => null);
  const shown =
    saved?.run?.state === "failed" &&
    !!saved.run.error &&
    problem.includes(saved.run.error) &&
    saved.status !== "approved" &&
    saved.status !== "published";
  redirect(shown ? back(id) : back(id, problem));
}

export async function refreshArticleAction(formData: FormData) {
  await requireOperator(formData);
  const id = idOf(formData);
  try {
    await engine(`/articles/${id}/refresh`, { method: "POST" });
  } catch (e) {
    redirect(back(id, errorOf(e)));
  }
  clearEngineCache();
  redirect(`${back(id)}?ok=${encodeURIComponent(`Article #${id} updated on your site.`)}`);
}

// A post sent as a WordPress draft: ask WordPress whether somebody has published it there since.
export async function checkDeliveryAction(formData: FormData) {
  await requireOperator(formData);
  const id = idOf(formData);
  let message: { ok?: string; err?: string };
  try {
    const out = await engine<{ ok: boolean; error?: string; delivery?: { state: string } }>(`/articles/${id}/check-delivery`, { method: "POST" });
    if (!out.ok) message = { err: out.error || "WordPress could not be checked." };
    else if (out.delivery?.state === "live") message = { ok: "The post is live on your site." };
    else if (out.delivery?.state === "failed") message = { err: "The post is no longer in WordPress." };
    else message = { ok: "It is still a draft in WordPress." };
  } catch (e) {
    message = { err: errorOf(e) };
  }
  clearEngineCache();
  revalidatePath("/");
  revalidatePath("/articles");
  redirect(message.err ? back(id, message.err) : `${back(id)}?ok=${encodeURIComponent(message.ok ?? "")}`);
}

// The engine's own reviewer reads the current text now. It never approves.
export async function reviewArticleAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  let problem = "";
  try {
    await engine(`/articles/${id}/judge`, { method: "POST", timeoutMs: 240_000 });
  } catch (e) {
    problem = errorOf(e);
  }
  clearEngineCache();
  for (const page of ["/approvals", "/articles", back(id)]) revalidatePath(page);
  redirect(problem ? back(id, problem) : `${back(id)}?ok=${encodeURIComponent("Reviewed. The scores are below.")}${NEXT}`);
}

export async function stageImagesAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  let message: { ok?: string; err?: string };
  try {
    message = stageImagesMessage(await engine<StageImagesResult>(`/articles/${id}/stage-images`, { method: "POST" }));
  } catch (e) {
    message = { err: errorOf(e) };
  }
  clearEngineCache();
  revalidatePath(back(id));
  redirect(imagesTab(id, message));
}

/* Per-image regenerate (Media tab): re-runs one staged slot through the same
   generation path as stage-images and redirects back with the cost detail in
   ?ok. Spends image credits — the button that calls this is confirm-gated. */
export async function regenerateImageAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  const name = String(formData.get("name") || "").trim();
  if (!name) redirect(imagesTab(id, { err: "image name missing" }));
  let detail = "";
  let skipped = "";
  try {
    const res = await engine<{ detail?: string; skipped?: string }>(
      `/articles/${id}/images/${encodeURIComponent(name)}/regenerate`,
      { method: "POST" },
    );
    detail = res?.detail || "";
    skipped = res?.skipped || "";
  } catch (e) {
    redirect(imagesTab(id, { err: errorOf(e) }));
  }
  clearEngineCache();
  revalidatePath(back(id));
  redirect(imagesTab(id, skipped ? { err: `The picture was not made again: ${plainPictureProblem(skipped)}` } : { ok: detail }));
}

export async function saveFaqsAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  const answers = formData.getAll("faq_answer").map((a) => String(a).trim());
  const faqs = formData
    .getAll("faq_question")
    .map((q, i) => ({ question: String(q).trim(), answer: answers[i] ?? "" }))
    .filter((f) => f.question || f.answer);
  try {
    await engine(`/articles/${id}/meta`, { method: "PATCH", json: { faqs } });
  } catch (e) {
    redirect(back(id, errorOf(e)));
  }
  clearEngineCache();
  revalidatePath("/articles");
  redirect(`${back(id)}?ok=${encodeURIComponent(`Questions saved for article #${id}.`)}`);
}

export async function patchMetaAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  const title = String(formData.get("title") || "");
  const slug = String(formData.get("slug") || "");
  const focus_keyword = String(formData.get("focus_keyword") || "");
  const summary = String(formData.get("summary") || "");
  const tldr = String(formData.get("tldr") || "");
  const fields: Record<string, string> = {};
  if (title) fields.title = title;
  if (slug) fields.slug = slug;
  if (focus_keyword) fields.focus_keyword = focus_keyword;
  if (summary) fields.summary = summary;
  if (tldr) fields.tldr = tldr;
  if (Object.keys(fields).length === 0) {
    redirect(back(id, "no fields supplied"));
  }
  try {
    await engine(`/articles/${id}/meta`, { method: "PATCH", json: fields });
  } catch (e) {
    redirect(back(id, errorOf(e)));
  }
  clearEngineCache();
  revalidatePath("/");
  revalidatePath("/articles");
  redirect(`${back(id)}?ok=${encodeURIComponent(`Changes saved for article #${id}.`)}`);
}

export async function patchContentAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData);
  const content_md = String(formData.get("content_md") || "");
  const note = String(formData.get("note") || "");
  try {
    await engine(`/articles/${id}/content`, {
      method: "PATCH",
      json: { content_md, note },
    });
  } catch (e) {
    redirect(back(id, errorOf(e)));
  }
  clearEngineCache();
  revalidatePath(back(id));
  revalidatePath("/articles");
  redirect(back(id));
}

export async function deleteArticleAction(formData: FormData) {
  await requireOperator(formData);
  const id = idOf(formData);
  try {
    await engine(`/articles/${id}`, { method: "DELETE" });
  } catch (e) {
    redirect(back(id, errorOf(e)));
  }
  clearEngineCache();
  revalidatePath("/");
  revalidatePath("/articles");
  redirect("/articles?deleted=" + id);
}

export async function deleteKeywordAction(formData: FormData) {
  await requireOperator(formData);
  const id = idOf(formData, "/articles/keywords");
  const site = String(formData.get("site") || "");
  try {
    await engine(`/keywords/${id}`, { method: "DELETE" });
  } catch (e) {
    redirect(`/articles/keywords?site=${encodeURIComponent(site)}&err=${encodeURIComponent(errorOf(e))}`);
  }
  clearEngineCache();
  revalidatePath("/");
  revalidatePath("/articles/keywords");
  redirect(`/articles/keywords?site=${encodeURIComponent(site)}&deleted=${id}`);
}

export async function prioritizeKeywordAction(formData: FormData) {
  await requireOperator(formData, "/articles", "reviewer");
  const id = idOf(formData, "/articles/keywords");
  const site = String(formData.get("site") || "");
  try {
    await engine(`/keywords/${id}/prioritize`, { method: "POST" });
  } catch (e) {
    redirect(`/articles/keywords?site=${encodeURIComponent(site)}&err=${encodeURIComponent(errorOf(e))}`);
  }
  clearEngineCache();
  revalidatePath("/");
  revalidatePath("/articles/keywords");
  redirect(`/articles/keywords?site=${encodeURIComponent(site)}&ok=${encodeURIComponent("Keyword boosted to top priority!")}`);
}
