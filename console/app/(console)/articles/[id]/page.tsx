import Link from "next/link";
import {
  engineCached,
  type ArticleList,
  type SiteSetup,
  engine,
  ArticleDetail,
  ArticleRunView, type ArticleMaterial,
  ArticleGate,
  LogsView,
  SiteList,
  WpPostReadback,
} from "@/lib/engine";
import {
  approveArticleAction,
  deleteArticleAction,
  patchMetaAction,
  saveFaqsAction,
  publishArticleAction,
  refreshArticleAction,
  stageImagesAction,
} from "@/actions/articles";
import {
  Alert,
  BTN_GHOST,
  BTN_PRIMARY,
  SectionCard,
} from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";
import { normalizeScores } from "@/lib/scores";
import { explainReasons, type GateItem } from "@/lib/gate-words";
import { pictureConnection } from "@/lib/image-result";
import { ContentWorkspace } from "@/lib/workspace";
import { MediaImage } from "@/lib/media";
import { CircleCheck, TriangleAlert } from "lucide-react";

import {
  CONFIRM,
  SUB_SCORES,
  str,
  ActionForm,
  ScoresCard,
  LivePostCard,
  MediaPanel,
  SerpPreview,
  FieldRow,
  ActivityPanel,
  PageHeaderLike,
} from "./parts";
import { articleFlow, upNext } from "./flow";
import { NextAction, StepTracker } from "./next-action";
import { shownStatus } from "@/lib/article-delivery";
import { BriefSection } from "./brief-section";
import { CheckCard, SendBackForm } from "./check-card";
import { OwnerMaterial } from "./owner-material";

export const dynamic = "force-dynamic";


/* Shared input styling. */
const FIELD_INPUT =
  "w-full rounded-md border border-line bg-page px-3 py-1.5 text-xs text-ink placeholder:text-ink-faint/70 focus:border-accent";

const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;


/* ── page ──────────────────────────────────────────────────────────────── */

/** The lines of a send back or a review's fixes, as saved on the article. */
function askedFor(request: unknown): string[] {
  const feedback = (request as { feedback?: unknown } | null | undefined)?.feedback;
  return Array.isArray(feedback) ? [...new Set(feedback.map((line) => String(line).trim()).filter(Boolean))] : [];
}

export default async function ArticlePage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  // ?ok= and ?err= are shown by the layout's FlashToaster, so the page does not repeat them.
  searchParams: Promise<{ tab?: string }>;
}) {
  const { id } = await params;
  const { tab = "content" } = await searchParams;
  let article: ArticleDetail | null = null;
  let error = "";
  try {
    article = await engine<ArticleDetail>(`/articles/${id}/content`);
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  if (!article) {
    return (
      <div className="space-y-4">
        <Link href="/articles" className="text-xs text-accent">
          ← All articles
        </Link>
        <Alert tone="error">{error || "Article not found."}</Alert>
      </div>
    );
  }

  const meta = (article.meta || {}) as Record<string, unknown>;
  const brief = (meta.brief && typeof meta.brief === "object" ? meta.brief : {}) as Record<string, unknown>;
  const faqs = Array.isArray(meta.faqs)
    ? (meta.faqs as unknown[]).filter(
        (f): f is { question: string; answer: string } =>
          !!f &&
          typeof f === "object" &&
          typeof (f as { question?: unknown }).question === "string" &&
          typeof (f as { answer?: unknown }).answer === "string",
      )
    : [];
  const images = Array.isArray(meta.images) ? meta.images : [];
  const editLog = Array.isArray(meta.edit_log) ? (meta.edit_log as Record<string, unknown>[]) : [];
  const summary = typeof meta.summary === "string" ? meta.summary : "";
  const keyword = str(meta.keyword) || str(brief.keyword);
  const metaDesc = str(brief.description) || str(meta.summary);
  const tldr = str(article.seo?.tldr);
  const focus = str(article.seo?.focus_keyword);
  const markdown = article.markdown || "";
  const words = markdown.trim() ? markdown.trim().split(/\s+/).length : 0;
  const wpPostId = typeof meta.wp_post_id === "number" ? meta.wp_post_id : null;
  const wpUrl = str(meta.wp_url);
  const lastEditAt = str(editLog.length ? editLog[editLog.length - 1]?.at : "").slice(0, 19).replace("T", " ");

  const [sitesRes, logsRes, gateRes, runRes, materialRes] = await Promise.allSettled([
    engine<SiteList>(`/sites`),
    engine<LogsView>(`/logs?limit=200`),
    // The engine's own verdict (fact-check vs stored research, draft checks, eval floor, AEO lint).
    // Only meaningful once there is content to assess; a failure just hides the panel.
    markdown.trim() ? engine<ArticleGate>(`/articles/${article.id}/gate`) : Promise.reject(new Error("no content")),
    engine<ArticleRunView>(`/articles/${article.id}/run`),
    // Absent on an older engine, which then shows no panel.
    engine<ArticleMaterial>(`/articles/${article.id}/material`),
  ]);
  const material = materialRes.status === "fulfilled" && materialRes.value?.questions ? materialRes.value : null;
  const engineGate = gateRes.status === "fulfilled" ? gateRes.value : null;
  const site =
    sitesRes.status === "fulfilled" ? sitesRes.value.sites.find((s) => s.id === article!.site_id) : undefined;
  const siteSlug = site?.slug ?? "";
  // What waits next on this site, and whether pictures can be made now. The run only knows how it was at that time.
  const ofSite = <T,>(path: string): Promise<T> =>
    siteSlug ? engineCached<T>(path, 2_000) : Promise.reject(new Error("the site could not be read"));
  const [listRes, setupRes] = await Promise.allSettled([
    ofSite<ArticleList>(`/articles?limit=100&site_slug=${encodeURIComponent(siteSlug)}`),
    ofSite<SiteSetup>(`/sites/${encodeURIComponent(siteSlug)}/setup`),
  ]);
  const pictures = setupRes.status === "fulfilled" ? setupRes.value.pictures : undefined;
  const publishMode = str(site?.settings?.publish_mode) || str(site?.publish_mode);
  const run = runRes.status === "fulfilled" ? runRes.value.run : null;
  const hasContent = !!markdown.trim();
  const delivery = article.delivery;
  const publishError =
    article.status !== "published"
      ? ""
      : delivery
        ? delivery.state === "failed" ? delivery.error || "Your site did not accept the post." : ""
        : wpPostId ? "" : str(meta.wp_error);
  const wpDraft = delivery?.state === "draft";
  const { phase, steps } = articleFlow({ status: article.status, hasContent, hasImages: images.length > 0, publishFailed: !!publishError, wpDraft, run });
  const running = phase === "running";
  // The address visitors use; a draft has none, and an older engine sends no delivery at all.
  const webAddress = (u: string) => /^https?:\/\//.test(u);
  const liveUrl = (delivery ? [delivery.url] : [wpUrl, str(article.url)]).find(webAddress) || "";
  const editUrl = delivery && webAddress(delivery.edit_url) ? delivery.edit_url : "";
  const briefText = str(brief.operator_brief) || str(brief.source_transcript);
  const logs = logsRes.status === "fulfilled" ? logsRes.value : null;
  const articleAudit = logs ? logs.audit.filter((a) => a.article_id === article!.id) : [];
  const articleCosts = logs ? logs.costs.filter((c) => c.article_id === article!.id) : [];

  const activeTab = ["content", "seo", "media", "activity"].includes(tab) ? tab : "content";
  const asking = !!material?.questions.some((q) => q.why);

  // Live readback only matters on the Content tab, only for published WP posts.
  let livePost: WpPostReadback | null = null;
  let liveError = "";
  if (activeTab === "content" && article.status === "published" && wpPostId) {
    try {
      // The site's own WordPress: without it the engine falls back to its environment and finds nothing.
      livePost = await engine<WpPostReadback>(`/wp/posts/${wpPostId}?site_slug=${encodeURIComponent(siteSlug)}`);
    } catch (e) {
      liveError = e instanceof Error ? e.message : String(e);
    }
  }

  const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const ns = normalizeScores(article.scores as Record<string, unknown> | null);
  const overall = ns.overall;
  const subs = SUB_SCORES.map((k) => ({
    k,
    v: ns.subScores[k] ?? num(article.scores?.[k]) ?? num((article.scores?.sub_scores as Record<string, unknown> | undefined)?.[k]),
  }));
  const subsPresent = subs.every((s) => s.v !== null);
  const slugOk = SLUG_RE.test(article.slug) && article.slug.length <= 80;

  // Nothing to judge without text, and nothing to decide while it is being written.
  const canDecide = hasContent && !running;
  const canApprove = canDecide && !["approved", "published", "rejected"].includes(article.status);
  const canSendReview = canDecide && ["drafted", "generated", "approved", "needs_review"].includes(article.status);

  const blocking = explainReasons(engineGate?.blocking ?? []);
  const toFix = canApprove && engineGate?.enforced ? blocking.length : 0;
  // What the gate does not say, but the owner should still see. Skipped when a blocking point already covers it.
  const extras: GateItem[] = [];
  if (images.length === 0) {
    extras.push(
      pictureConnection(pictures).ready
        ? { title: "There are no pictures yet", fix: "Make them on the Images tab. Publishing also adds missing ones.", target: "media" }
        : { title: "There are no pictures yet", fix: "Connect the picture service first. The button is at the top of this page.", target: null },
    );
  }
  if (faqs.length === 0 && !engineGate?.blocking.some((b) => b.startsWith("draft check 'faqs'"))) {
    extras.push({ title: "There are no questions and answers", fix: "Rewrite the article to add them.", target: null });
  }
  if (!slugOk) {
    extras.push({ title: "The page address is missing or not tidy", fix: "Use short lower-case words joined by hyphens.", target: "seo" });
  }
  const suggestions = [...explainReasons(engineGate?.warnings ?? []), ...extras];

  return (
    <div className="space-y-5">
      <PageHeaderLike
        article={article}
        shownStatus={publishError ? "not_sent" : shownStatus({ status: article.status, delivery: delivery?.state })}
        siteSlug={siteSlug}
        siteName={site?.name || siteSlug}
        keyword={keyword}
        words={words}
        editCount={editLog.length}
        headerActions={
          article.status === "published" && !running && !publishError ? (
            <>
              <ActionForm
                action={refreshArticleAction}
                id={article.id}
                className={BTN_GHOST}
                confirmMessage={wpDraft ? "Update the draft in WordPress with the current text?" : "Update the live post now with the current text?"}
                pendingLabel="Updating…"
              >
                {wpDraft ? "Update the draft" : "Update the live post"}
              </ActionForm>
              <ActionForm
                action={stageImagesAction}
                id={article.id}
                className={BTN_GHOST}
                confirmMessage={CONFIRM.stageImages}
                pendingLabel="Making pictures…"
              >
                Make missing pictures
              </ActionForm>
            </>
          ) : null
        }
      />

      <StepTracker steps={steps} />
      <NextAction
        phase={phase}
        articleId={article.id}
        siteSlug={siteSlug}
        hasContent={hasContent}
        needsReview={article.status === "needs_review"}
        toFix={toFix}
        siteType={site?.site_type ?? ""}
        publishMode={publishMode}
        run={run}
        hasImages={images.length > 0}
        pictures={pictures}
        liveUrl={liveUrl}
        editUrl={editUrl}
        wpDraft={wpDraft}
        publishError={publishError}
        rejection={str((meta.rejected as { reason?: unknown } | undefined)?.reason)}
        asked={askedFor(meta.revision_request)}
        next={upNext(listRes.status === "fulfilled" ? listRes.value.articles : [], { id: article.id, site: siteSlug })}
      />

      {activeTab === "content" && canApprove ? (
        <CheckCard
          articleId={article.id}
          checked={!!engineGate}
          enforced={engineGate?.enforced ?? true}
          blocking={blocking}
          suggestions={suggestions}
          score={overall}
          selfScored={!subsPresent}
          review={article.review}
          handover={article.handover}
          briefText={briefText || `Topic: ${article.title || keyword}\nMain keyword: ${keyword}`}
          evidence={str(brief.owner_evidence)}
          canSendReview={canSendReview}
          questions={asking ? material!.questions : []}
        />
      ) : activeTab === "content" && canSendReview ? (
        <SectionCard title="Approved" id="decision">
          <SendBackForm articleId={article.id} />
        </SectionCard>
      ) : null}

      {activeTab === "content" && material && !running && !["published", "rejected"].includes(article.status) ? (
        <OwnerMaterial articleId={article.id} material={material} open={!hasContent && material.questions.every((q) => !q.answer)} asked={asking && canApprove} />
      ) : null}

      {/* tabs: the ?tab= values stay; only the names are plain */}
      <nav aria-label="Article sections" className="flex flex-wrap items-center gap-1 border-b border-line">
        {[
          { key: "content", label: "Content" },
          { key: "seo", label: "Search preview" },
          { key: "media", label: "Images" },
          { key: "activity", label: "History", count: articleAudit.length },
        ].map((t) => (
          <Link
            key={t.key}
            href={`/articles/${article!.id}${t.key === "content" ? "" : `?tab=${t.key}`}`}
            aria-current={activeTab === t.key ? "page" : undefined}
            className={`flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm transition-colors ${
              activeTab === t.key
                ? "border-accent font-medium text-ink"
                : "border-transparent text-ink-faint hover:text-ink-dim"
            }`}
          >
            {t.label}
            {t.count ? (
              <span className="rounded-full bg-surface px-1.5 py-0.5 font-mono text-[10px] leading-none text-ink-faint">
                {t.count}
              </span>
            ) : null}
          </Link>
        ))}
      </nav>

      {activeTab === "content" ? (
        <div className="min-w-0 space-y-4">
            {canDecide ? (
              <div id="editor">
                <ContentWorkspace
                  key={`${editLog.length}:${markdown.length}`}
                  articleId={article.id}
                  markdown={markdown}
                  editCount={editLog.length}
                  decideHref={phase === "review" ? `/articles/${article.id}#decision` : undefined}
                />
              </div>
            ) : null}
            <BriefSection
              key={`${briefText}\n${str(brief.owner_evidence)}`}
              articleId={article.id}
              text={briefText}
              evidence={str(brief.owner_evidence)}
              starter={`Topic: ${article.title || keyword}\nMain keyword: ${keyword}`}
              editable={!running}
              hasContent={hasContent}
            />
            {!hasContent && !running ? (
              <details className="rounded-xl border border-line bg-card p-4">
                <summary className="touch-h cursor-pointer text-sm text-ink-dim">Write it yourself instead</summary>
                <div className="mt-3">
                  <ContentWorkspace articleId={article.id} markdown="" editCount={editLog.length} />
                </div>
              </details>
            ) : null}
            {canDecide ? (
              <ScoresCard overall={overall} subs={subs} subsPresent={subsPresent} />
            ) : null}
            {article.status === "published" && wpPostId ? (
              <LivePostCard
                wpPostId={wpPostId}
                wpUrl={liveUrl}
                markdown={markdown}
                words={words}
                lastEditAt={lastEditAt}
                livePost={livePost}
                liveError={liveError}
              />
            ) : null}
            {/* A WordPress article without a post never arrived; the card above already says so. */}
            {article.status === "published" && !wpPostId && site?.site_type !== "wordpress" ? (
              <SectionCard title="Your site">
                <p className="text-sm leading-6 text-ink-dim">
                  Your own website shows this article. After an edit, press &quot;Update the live post&quot; so it picks
                  up the new text.
                </p>
              </SectionCard>
            ) : null}
            {(article.status === "approved" || article.status === "published") && article.url ? (
              <SectionCard title="What your site receives">
                <dl className="space-y-2 text-xs">
                  <div className="flex flex-col gap-0.5">
                    <dt className="text-ink-faint">Page link</dt>
                    <dd className="break-all font-mono text-ink-dim">{liveUrl || article.url}</dd>
                  </div>
                  {article.seo?.title ? (
                    <div className="flex flex-col gap-0.5">
                      <dt className="text-ink-faint">Search title</dt>
                      <dd className="text-ink-dim">{article.seo.title}</dd>
                    </div>
                  ) : null}
                  {article.seo?.description ? (
                    <div className="flex flex-col gap-0.5">
                      <dt className="text-ink-faint">Search description</dt>
                      <dd className="text-ink-dim">{article.seo.description}</dd>
                    </div>
                  ) : null}
                  {faqs.length > 0 ? (
                    <p className="text-ink-faint">
                      {faqs.length} question{faqs.length === 1 ? "" : "s"} and answers
                    </p>
                  ) : null}
                </dl>
              </SectionCard>
            ) : null}
        </div>
      ) : null}

      {activeTab === "seo" ? (
        <div className="space-y-4">
          <SerpPreview article={article} />

          <SectionCard title="Details">
            <dl>
              <FieldRow label="Title">{article.title || "None"}</FieldRow>
              <FieldRow label="Page address">
                <span className="inline-flex items-center gap-1.5 font-mono">
                  /{article.slug}
                  {slugOk ? (
                    <CircleCheck className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" aria-hidden />
                  ) : (
                    <>
                      <TriangleAlert className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" aria-hidden />
                      <span className="font-sans">needs tidying</span>
                    </>
                  )}
                </span>
              </FieldRow>
              <FieldRow label="Main keyword">{focus || keyword || "None"}</FieldRow>
              <FieldRow label="Search description">{metaDesc || "None"}</FieldRow>
              <FieldRow label="Short answer at the top">{tldr || "None"}</FieldRow>
              <FieldRow label="Summary">{summary || "None"}</FieldRow>
              <FieldRow label="Page link">
                {article.url ? (
                  <a href={article.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                    {article.url}
                  </a>
                ) : (
                  "Add your website address in the site settings to get one"
                )}
              </FieldRow>
            </dl>
            <p className="mt-3 border-t border-line/60 pt-3 text-[11px] leading-5 text-ink-faint">
              These are filled in when the article is written. You can change them below. Changing an approved article
              means you approve it again; a published one changes when you update the live post.
            </p>
          </SectionCard>

          <SectionCard title="Change these details">
            <form action={patchMetaAction} className="space-y-3">
              <input type="hidden" name="id" value={article.id} />
              <FieldRow label="Title">
                <input aria-label="Title" type="text" name="title" defaultValue={article.title || ""} className={FIELD_INPUT} />
              </FieldRow>
              <FieldRow label="Page address">
                <input aria-label="Page address" type="text" name="slug" defaultValue={article.slug || ""} className={FIELD_INPUT} />
              </FieldRow>
              <FieldRow label="Main keyword">
                <input aria-label="Main keyword"
                  type="text"
                  name="focus_keyword"
                  defaultValue={focus || keyword || ""}
                  className={FIELD_INPUT}
                />
              </FieldRow>
              <FieldRow label="Summary">
                <input aria-label="Summary" type="text" name="summary" defaultValue={summary || ""} className={FIELD_INPUT} />
              </FieldRow>
              <FieldRow label="Short answer at the top">
                <input aria-label="Short answer at the top" type="text" name="tldr" defaultValue={tldr || ""} className={FIELD_INPUT} />
              </FieldRow>
              <div className="flex flex-wrap items-center gap-3 border-t border-line/60 pt-3">
                <PendingButton className={BTN_PRIMARY} pendingLabel="Saving…">
                  Save changes
                </PendingButton>
                <p className="text-[11px] leading-5 text-ink-faint">
                  A box left empty keeps its old value.
                </p>
              </div>
            </form>
          </SectionCard>

            <SectionCard title={`Questions and answers (${faqs.length})`} id="faqs">
            {faqs.length === 0 ? (
              <p className="text-sm text-ink-faint">None yet. They are added when the article is written.</p>
            ) : (
              <div className="space-y-4">
                <form action={saveFaqsAction} className="space-y-4">
                  <input type="hidden" name="id" value={article.id} />
                  <ol className="space-y-3">
                    {[...faqs, { question: "", answer: "" }].map((f, i) => (
                      <li key={`${i}-${f.question}`} className="space-y-1.5">
                        <input
                          aria-label={i < faqs.length ? `Question ${i + 1}` : "New question"}
                          type="text"
                          name="faq_question"
                          maxLength={300}
                          defaultValue={f.question}
                          placeholder={i < faqs.length ? undefined : "Add another question"}
                          className={FIELD_INPUT}
                        />
                        <textarea
                          aria-label={i < faqs.length ? `Answer ${i + 1}` : "New answer"}
                          name="faq_answer"
                          maxLength={2000}
                          rows={3}
                          defaultValue={f.answer}
                          placeholder={i < faqs.length ? undefined : "Its answer"}
                          className={FIELD_INPUT}
                        />
                      </li>
                    ))}
                  </ol>
                  <div className="flex flex-wrap items-center gap-3">
                    <PendingButton className={BTN_PRIMARY} pendingLabel="Saving…">
                      Save questions
                    </PendingButton>
                    <p className="text-[11px] leading-5 text-ink-faint">Empty both boxes of a pair to remove it.</p>
                  </div>
                </form>
                <details className="text-xs text-ink-faint">
                  <summary className="cursor-pointer hover:text-ink-dim">Advanced: the saved data</summary>
                  <pre className="mt-2 max-h-60 overflow-auto rounded-lg border border-line bg-page p-3 text-[11px] text-ink-faint">
                    {JSON.stringify(meta.faqs, null, 2)}
                  </pre>
                </details>
              </div>
            )}
          </SectionCard>

          {article.schema?.article || article.schema?.faq ? (
            <details className="rounded-xl border border-line bg-card p-4 text-xs">
              <summary className="touch-h cursor-pointer text-sm text-ink-dim">Advanced: code for search engines</summary>
              <pre className="mt-2 max-h-72 overflow-auto rounded-lg border border-line bg-page p-3 text-[11px] leading-5 text-ink-faint">
                {JSON.stringify(article.schema, null, 2)}
              </pre>
            </details>
          ) : null}
        </div>
      ) : null}

      {activeTab === "media" ? <MediaPanel articleId={article.id} images={images as MediaImage[]} busy={running} /> : null}
      {activeTab === "activity" ? <ActivityPanel audit={articleAudit} costs={articleCosts} /> : null}

      <form action={deleteArticleAction} className="flex justify-end border-t border-line/60 pt-3">
        <input type="hidden" name="id" value={article.id} />
        <PendingButton
          className="touch-h text-xs text-rose-700 underline underline-offset-2 dark:text-rose-300"
          confirmTitle="Delete this article"
          confirmMessage={
            article.status === "published"
              ? "Delete this article from ContentFTE? The post on your website is not taken down: do that there. This cannot be undone."
              : "Delete this article? The text is gone for good. What it cost still counts for this month."
          }
          confirmButtonLabel="Delete"
          confirmVariant="danger"
          pendingLabel="Deleting…"
        >
          Delete article
        </PendingButton>
      </form>
    </div>
  );
}
