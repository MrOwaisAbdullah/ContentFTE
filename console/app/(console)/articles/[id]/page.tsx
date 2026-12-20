import Link from "next/link";
import {
  engine,
  ArticleDetail,
  ArticleGate,
  LogsView,
  SiteList,
  WpPostReadback,
} from "@/lib/engine";
import {
  approveArticleAction,
  deleteArticleAction,
  generateArticleAction,
  patchMetaAction,
  publishArticleAction,
  refreshArticleAction,
  stageImagesAction,
} from "@/actions/articles";
import {
  Alert,
  BTN_GHOST,
  BTN_GOLD,
  BTN_PRIMARY,
  SectionCard,
} from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";
import { evalVerdict, normalizeScores, PUBLISH_THRESHOLD, SUB_SCORE_FLOOR } from "@/lib/scores";
import { ContentWorkspace } from "@/lib/workspace";
import { MediaImage } from "@/lib/media";
import { Braces, CircleCheck, TriangleAlert } from "lucide-react";

import {
  CONFIRM,
  SUB_SCORES,
  str,
  ActionForm,
  ChecklistRow,
  Checklist,
  ScoresCard,
  LivePostCard,
  MediaPanel,
  SerpPreview,
  FieldRow,
  ActivityPanel,
  PageHeaderLike,
} from "./parts";

export const dynamic = "force-dynamic";


/* Shared input styling (matches the review-note input in the Decision card). */
const FIELD_INPUT =
  "w-full rounded-md border border-line bg-page px-3 py-1.5 text-xs text-ink placeholder:text-ink-faint/70 focus:border-accent";

const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;


/* ── page ──────────────────────────────────────────────────────────────── */

export default async function ArticlePage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ err?: string; ok?: string; tab?: string }>;
}) {
  const { id } = await params;
  const { err = "", ok = "", tab = "content" } = await searchParams;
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
          ← articles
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

  const [sitesRes, logsRes, gateRes] = await Promise.allSettled([
    engine<SiteList>(`/sites`),
    engine<LogsView>(`/logs?limit=200`),
    // The engine's own verdict (fact-check vs stored research, draft checks, eval floor, AEO lint).
    // Only meaningful once there is content to assess; a failure just hides the panel.
    markdown.trim() ? engine<ArticleGate>(`/articles/${article.id}/gate`) : Promise.reject(new Error("no content")),
  ]);
  const engineGate = gateRes.status === "fulfilled" ? gateRes.value : null;
  const siteSlug =
    sitesRes.status === "fulfilled"
      ? (sitesRes.value.sites.find((s) => s.id === article!.site_id)?.slug ?? "")
      : "";
  const logs = logsRes.status === "fulfilled" ? logsRes.value : null;
  const articleAudit = logs ? logs.audit.filter((a) => a.article_id === article!.id) : [];
  const articleCosts = logs ? logs.costs.filter((c) => c.article_id === article!.id) : [];

  const activeTab = ["content", "seo", "media", "activity"].includes(tab) ? tab : "content";

  // Live readback only matters on the Content tab, only for published WP posts.
  let livePost: WpPostReadback | null = null;
  let liveError = "";
  if (activeTab === "content" && article.status === "published" && wpPostId) {
    try {
      livePost = await engine<WpPostReadback>(`/wp/posts/${wpPostId}`);
    } catch (e) {
      liveError = e instanceof Error ? e.message : String(e);
    }
  }

  /* checklist — same rule as lib/eval_gate.check_gate, honest about
     legacy runs whose scores only carry {overall}. */
  const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const ns = normalizeScores(article.scores as Record<string, unknown> | null);
  // Prefer the normalized overall; fall back to quality/sub-scores (legacy).
  const overall = ns.overall;
  const subs = SUB_SCORES.map((k) => ({
    k,
    v: ns.subScores[k] ?? num(article.scores?.[k]) ?? num((article.scores?.sub_scores as Record<string, unknown> | undefined)?.[k]),
  }));
  const subsPresent = subs.every((s) => s.v !== null);
  const subMap: Record<string, number> = {};
  for (const s of subs) if (s.v !== null) subMap[s.k] = s.v;
  // lib/scores.evalVerdict mirrors lib/eval_gate.check_gate INCLUDING the SEO-09 cap; when the engine's own
  // gate report is available its eval failures are authoritative (it knows EVAL_OVERALL_TOLERANCE).
  const verdict = evalVerdict(overall, subMap);
  const engineEvalFailures = engineGate
    ? engineGate.blocking.filter((b) => b.startsWith("eval gate: ")).map((b) => b.slice("eval gate: ".length))
    : null;
  const gateFailures = engineEvalFailures && subsPresent ? engineEvalFailures : verdict.failures;
  const gatePass = overall !== null && subsPresent && gateFailures.length === 0;

  let qualityValue: string;
  if (overall === null) qualityValue = "No eval recorded — run Generate first.";
  else if (gatePass) qualityValue = `overall ${overall} · all six sub-scores clear the ${SUB_SCORE_FLOOR} floor`;
  else if (!subsPresent && overall >= PUBLISH_THRESHOLD)
    qualityValue = `overall ${overall} · six sub-scores not recorded (pre-gate run)`;
  else if (!subsPresent) qualityValue = `overall ${overall} < ${PUBLISH_THRESHOLD} · sub-scores not recorded`;
  else qualityValue = gateFailures.join(" · ");

  const slugOk = SLUG_RE.test(article.slug) && article.slug.length <= 80;
  const checklist: ChecklistRow[] = [
    {
      key: "quality",
      label: "Quality gate",
      tier: overall === null ? "info" : gatePass ? "pass" : "warn",
      value: qualityValue,
      href: overall !== null ? "#scores" : undefined,
    },
    {
      key: "images",
      label: "Images staged",
      tier: images.length > 0 ? "pass" : article.status === "published" ? "info" : "warn",
      value:
        images.length > 0
          ? `${images.length} staged — featured + inline art ready`
          : article.status === "published"
            ? "None — published without staged inline art."
            : "None staged — Stage images before publishing (WP publish also auto-stages).",
      href: images.length > 0 ? "?tab=media" : undefined,
    },
    {
      key: "faqs",
      label: "FAQs",
      tier: faqs.length > 0 ? "pass" : "warn",
      value:
        faqs.length > 0
          ? `${faqs.length} Q/A pairs — FAQ JSON-LD rides along on delivery`
          : "None — no FAQ schema / AEO answer block on this article.",
      href: "?tab=seo#faqs",
    },
    {
      key: "slug",
      label: "Slug",
      tier: slugOk ? "pass" : "warn",
      value: slugOk ? `/${article.slug}` : `“${article.slug || "untitled"}” — invalid or missing; delivery falls back to a title-derived slug.`,
      href: "?tab=seo",
    },
  ];

  const canApprove = article.status !== "approved" && article.status !== "published";
  const canSendReview = ["generated", "approved", "needs_review"].includes(article.status);
  const canPublish = article.status === "approved";

  return (
    <div className="space-y-5">
      <PageHeaderLike
        article={article}
        siteSlug={siteSlug}
        keyword={keyword}
        words={words}
        editCount={editLog.length}
        headerActions={
          <>
            {article.status === "briefed" ? (
              <ActionForm
                action={generateArticleAction}
                id={article.id}
                className={BTN_GHOST}
                confirmMessage={CONFIRM.generate}
                pendingLabel="Generating…"
              >
                Generate
              </ActionForm>
            ) : null}
            {article.status === "published" ? (
              <>
                <ActionForm
                  action={refreshArticleAction}
                  id={article.id}
                  className={BTN_GHOST}
                  confirmMessage="Refresh the live post now? It re-renders the current markdown onto the existing WP post."
                  pendingLabel="Refreshing…"
                >
                  Refresh live post
                </ActionForm>
                <ActionForm
                  action={stageImagesAction}
                  id={article.id}
                  className={BTN_GHOST}
                  confirmMessage={CONFIRM.stageImages}
                  pendingLabel="Staging…"
                >
                  Stage images
                </ActionForm>
              </>
            ) : null}
          </>
        }
      />

      {err ? <Alert tone="error">{err}</Alert> : null}
      {ok ? <Alert tone="success">{ok}</Alert> : null}

      {/* tabs — plan §5: Content · SEO & meta · Media · Activity */}
      <nav aria-label="Article sections" className="flex flex-wrap items-center gap-1 border-b border-line">
        {[
          { key: "content", label: "Content" },
          { key: "seo", label: "SEO & meta" },
          { key: "media", label: "Media" },
          { key: "activity", label: "Activity", count: articleAudit.length },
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
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
          <div className="min-w-0 space-y-4">
            <ContentWorkspace articleId={article.id} markdown={markdown} editCount={editLog.length} />
            <ScoresCard overall={overall} subs={subs} subsPresent={subsPresent} raw={article.scores || {}} />
            {article.status === "published" && wpPostId ? (
              <LivePostCard
                wpPostId={wpPostId}
                wpUrl={wpUrl}
                markdown={markdown}
                words={words}
                lastEditAt={lastEditAt}
                livePost={livePost}
                liveError={liveError}
              />
            ) : null}
            {article.status === "published" && !wpPostId ? (
              <SectionCard title="Live delivery">
                <Alert tone="info">
                  Custom site — no remote post to read back and diff. After edits, re-pull{" "}
                  <code className="font-mono text-[11px]">GET /articles/{article.id}/content</code> at the site or
                  re-deliver the payload (&quot;Refresh live post&quot; re-renders it for pull).
                </Alert>
              </SectionCard>
            ) : null}
            {(article.status === "approved" || article.status === "published") && article.url ? (
              <SectionCard title="Delivery payload (what the site receives)">
                <dl className="space-y-2 text-xs">
                  <div className="flex flex-col gap-0.5">
                    <dt className="text-ink-faint">URL</dt>
                    <dd className="break-all font-mono text-ink-dim">{article.url}</dd>
                  </div>
                  {article.seo?.title ? (
                    <div className="flex flex-col gap-0.5">
                      <dt className="text-ink-faint">SEO title</dt>
                      <dd className="text-ink-dim">{article.seo.title}</dd>
                    </div>
                  ) : null}
                  {article.seo?.description ? (
                    <div className="flex flex-col gap-0.5">
                      <dt className="text-ink-faint">Meta description</dt>
                      <dd className="text-ink-dim">{article.seo.description}</dd>
                    </div>
                  ) : null}
                  <div className="flex flex-wrap gap-3 pt-1">
                    {faqs.length > 0 ? (
                      <span className="text-[11px] font-mono text-ink-faint">{faqs.length} FAQ{faqs.length === 1 ? "" : "s"} (JSON-LD)</span>
                    ) : null}
                    {article.schema?.article ? (
                      <span className="text-[11px] font-mono text-ink-faint">Article schema</span>
                    ) : null}
                    {article.schema?.faq ? (
                      <span className="text-[11px] font-mono text-ink-faint">FAQ schema</span>
                    ) : null}
                  </div>
                </dl>
              </SectionCard>
            ) : null}
          </div>

          <div className="space-y-4">
            <Checklist rows={checklist} />
            <SectionCard title="Decision">
              <div className="space-y-3">
                {overall !== null && !gatePass && canApprove ? (
                  <Alert tone="warn">
                    {subsPresent
                      ? `Engine gate not clear: ${gateFailures.join("; ")}. Approve only as an explicit override.`
                      : "Six sub-scores weren't recorded for this run — the gate can't be fully re-verified from stored scores."}
                  </Alert>
                ) : null}
                {engineGate && !engineGate.pass && canApprove ? (
                  <Alert tone="error">
                    <div className="space-y-1">
                      <p className="font-semibold">
                        Quality gate {engineGate.enforced ? "will refuse this approval" : "(report-only mode)"}:
                      </p>
                      <ul className="list-disc space-y-0.5 pl-4">
                        {engineGate.blocking.map((b) => (
                          <li key={b}>{b}</li>
                        ))}
                      </ul>
                    </div>
                  </Alert>
                ) : null}
                {engineGate && engineGate.warnings.length > 0 && canApprove ? (
                  <details className="rounded-md border border-line/60 bg-page/40 px-3 py-2 text-[11px] text-ink-dim">
                    <summary className="cursor-pointer text-ink-faint">
                      {engineGate.warnings.length} advisory note{engineGate.warnings.length === 1 ? "" : "s"}
                    </summary>
                    <ul className="mt-2 list-disc space-y-1 pl-4">
                      {engineGate.warnings.map((w) => (
                        <li key={w}>{w}</li>
                      ))}
                    </ul>
                  </details>
                ) : null}
                {canApprove ? (
                  <form action={approveArticleAction} className="space-y-2">
                    <input type="hidden" name="id" value={article.id} />
                    <input type="hidden" name="approved" value="1" />
                    {engineGate && !engineGate.pass && engineGate.enforced ? (
                      <label className="flex items-start gap-2 text-[11px] leading-4 text-ink-dim">
                        <input type="checkbox" name="force" value="1" className="mt-0.5 h-3.5 w-3.5 accent-accent" />
                        <span>
                          Override the quality gate. The failures above are recorded in the audit log as
                          knowingly overridden.
                        </span>
                      </label>
                    ) : null}
                    <input aria-label="Approval note"
                      name="note"
                      placeholder="Approval note - why it passes (optional)"
                      className="w-full rounded-md border border-line bg-page px-3 py-1.5 text-xs text-ink placeholder:text-ink-faint/70 focus:border-accent"
                    />
                    <PendingButton className={`${BTN_GOLD} w-full`} pendingLabel="Approving…">
                      Approve
                    </PendingButton>
                  </form>
                ) : null}
                {canSendReview ? (
                  <form action={approveArticleAction} className={canApprove ? "space-y-2 border-t border-line/60 pt-3" : "space-y-2"}>
                    <input type="hidden" name="id" value={article.id} />
                    <input type="hidden" name="approved" value="0" />
                    <input aria-label="Review note"
                      name="note"
                      placeholder="Review note — why it's not ready / what changed"
                      className="w-full rounded-md border border-line bg-page px-3 py-1.5 text-xs text-ink placeholder:text-ink-faint/70 focus:border-accent"
                    />
                    <PendingButton className={`${BTN_GHOST} w-full`} pendingLabel="Sending…">
                      Send to review
                    </PendingButton>
                  </form>
                ) : null}
                {canPublish ? (
                  <form action={publishArticleAction} className="border-t border-line/60 pt-3">
                    <input type="hidden" name="id" value={article.id} />
                    <input type="hidden" name="mode" value="draft" />
                    <PendingButton
                      className={`${BTN_PRIMARY} w-full`}
                      confirmMessage={CONFIRM.publishDraft}
                      pendingLabel="Publishing…"
                    >
                      Publish (draft)
                    </PendingButton>
                  </form>
                ) : null}
                {article.status === "published" ? (
                  <p className="border-t border-line/60 pt-3 text-[11px] leading-5 text-ink-faint">
                    Published. Header actions: <span className="text-ink-dim">Refresh live post</span> pushes the current
                    markdown to the live post; <span className="text-ink-dim">Stage images</span> fills inline art.
                  </p>
                ) : null}
                {article.status === "briefed" ? (
                  <p className="border-t border-line/60 pt-3 text-[11px] leading-5 text-ink-faint">
                    Briefed — <span className="text-ink-dim">Generate</span> writes, evaluates and scores the draft
                    before this becomes a real approval decision.
                  </p>
                ) : null}

                <div className="border-t border-line/60 pt-3">
                  <form action={deleteArticleAction}>
                    <input type="hidden" name="id" value={article.id} />
                    <PendingButton
                      className="w-full rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/20"
                      confirmMessage="Are you sure you want to delete this article? This action cannot be undone."
                      pendingLabel="Deleting…"
                    >
                      Delete article
                    </PendingButton>
                  </form>
                </div>
              </div>
            </SectionCard>
          </div>
        </div>
      ) : null}

      {activeTab === "seo" ? (
        <div className="space-y-4">
          <SerpPreview article={article} />

          <SectionCard title="Fields">
            <dl>
              <FieldRow label="Title">{article.title || "—"}</FieldRow>
              <FieldRow label="Slug">
                <span className="inline-flex items-center gap-1.5 font-mono">
                  /{article.slug}
                  {slugOk ? (
                    <CircleCheck className="h-3.5 w-3.5 text-emerald-400" aria-hidden />
                  ) : (
                    <TriangleAlert className="h-3.5 w-3.5 text-amber-400" aria-hidden />
                  )}
                </span>
              </FieldRow>
              <FieldRow label="Focus keyphrase">{focus || keyword || "—"}</FieldRow>
              <FieldRow label="Meta description">{metaDesc || "—"}</FieldRow>
              <FieldRow label="TL;DR (AEO)">{tldr || "—"}</FieldRow>
              <FieldRow label="Summary">{summary || "—"}</FieldRow>
              <FieldRow label="Delivery URL">
                {article.url ? (
                  <a href={article.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                    {article.url}
                  </a>
                ) : (
                  "— set the site base_url to get one"
                )}
              </FieldRow>
            </dl>
            <p className="mt-3 border-t border-line/60 pt-3 text-[11px] leading-5 text-ink-faint">
              Title / slug / meta are derived from the brief + generator and travel with the delivery payload.
              They&apos;re operator-editable in the card below — every change lands in the payload immediately; an
              approved article reopens for review, a published one picks the values up on the next refresh.
            </p>
          </SectionCard>

          <SectionCard title="Edit meta fields">
            <form action={patchMetaAction} className="space-y-3">
              <input type="hidden" name="id" value={article.id} />
              <FieldRow label="Title">
                <input aria-label="Title" type="text" name="title" defaultValue={article.title || ""} className={FIELD_INPUT} />
              </FieldRow>
              <FieldRow label="Slug">
                <input aria-label="Slug" type="text" name="slug" defaultValue={article.slug || ""} className={FIELD_INPUT} />
              </FieldRow>
              <FieldRow label="Focus keyphrase">
                <input aria-label="Focus keyword"
                  type="text"
                  name="focus_keyword"
                  defaultValue={focus || keyword || ""}
                  className={FIELD_INPUT}
                />
              </FieldRow>
              <FieldRow label="Summary">
                <input aria-label="Summary" type="text" name="summary" defaultValue={summary || ""} className={FIELD_INPUT} />
              </FieldRow>
              <FieldRow label="TL;DR (AEO)">
                <input aria-label="TL;DR" type="text" name="tldr" defaultValue={tldr || ""} className={FIELD_INPUT} />
              </FieldRow>
              <div className="flex flex-wrap items-center gap-3 border-t border-line/60 pt-3">
                <PendingButton className={BTN_PRIMARY} pendingLabel="Saving…">
                  Save meta
                </PendingButton>
                <p className="text-[11px] leading-5 text-ink-faint">
                  Empty fields are left unchanged. Focus keyphrase writes the article&apos;s registered phrase.
                </p>
              </div>
            </form>
          </SectionCard>

            <SectionCard title={`FAQs (${faqs.length})`} id="faqs">
            {faqs.length === 0 ? (
              <p className="text-sm text-ink-faint">No FAQs yet — they arrive with Generate (5–7 per the brief gate).</p>
            ) : (
              <div className="space-y-4">
                <ol className="space-y-3">
                  {faqs.map((f, i) => (
                    <li key={i} className="text-xs">
                      <p className="font-medium text-ink">{f.question}</p>
                      <p className="mt-0.5 leading-5 text-ink-dim">{f.answer}</p>
                    </li>
                  ))}
                </ol>
                <details className="text-xs text-ink-faint">
                  <summary className="cursor-pointer hover:text-ink-dim">Raw FAQ JSON</summary>
                  <pre className="mt-2 max-h-60 overflow-auto rounded-lg border border-line bg-page p-3 text-[11px] text-ink-faint">
                    {JSON.stringify(meta.faqs, null, 2)}
                  </pre>
                </details>
              </div>
            )}
          </SectionCard>

          <SectionCard title="JSON-LD schema">
            {article.schema?.article || article.schema?.faq ? (
              <div className="space-y-2">
                {article.schema?.article ? (
                  <details className="text-xs">
                    <summary className="flex cursor-pointer items-center gap-1.5 text-ink-dim hover:text-ink">
                      <Braces className="h-3.5 w-3.5" aria-hidden /> Article schema
                    </summary>
                    <pre className="mt-2 max-h-72 overflow-auto rounded-lg border border-line bg-page p-3 text-[11px] leading-5 text-ink-faint">
                      {JSON.stringify(article.schema.article, null, 2)}
                    </pre>
                  </details>
                ) : null}
                {article.schema?.faq ? (
                  <details className="text-xs">
                    <summary className="flex cursor-pointer items-center gap-1.5 text-ink-dim hover:text-ink">
                      <Braces className="h-3.5 w-3.5" aria-hidden /> FAQ schema
                    </summary>
                    <pre className="mt-2 max-h-72 overflow-auto rounded-lg border border-line bg-page p-3 text-[11px] leading-5 text-ink-faint">
                      {JSON.stringify(article.schema.faq, null, 2)}
                    </pre>
                  </details>
                ) : null}
              </div>
            ) : (
              <p className="text-sm text-ink-faint">
                No schema yet — Article + FAQ JSON-LD ships with delivery once the article has content.
              </p>
            )}
          </SectionCard>
        </div>
      ) : null}

      {activeTab === "media" ? <MediaPanel articleId={article.id} images={images as MediaImage[]} /> : null}
      {activeTab === "activity" ? <ActivityPanel audit={articleAudit} costs={articleCosts} /> : null}
    </div>
  );
}
