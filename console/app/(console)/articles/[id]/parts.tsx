/* Presentational pieces of the article page (CON-12): split out of page.tsx so the page keeps only data
   loading and layout. */
import Link from "next/link";
import {
  ArticleDetail,
  LogsView,
  WpPostReadback,
} from "@/lib/engine";
import { regenerateImageAction, stageImagesAction } from "@/actions/articles";
import {
  actionColor,
  Alert,
  BTN_GOLD,
  Pill,
  SectionCard,
  fmtCost,
  fmtScore,
} from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";
import { normalizeScores, PUBLISH_THRESHOLD, SUB_SCORE_FLOOR } from "@/lib/scores";
import { MediaCard, MediaImage } from "@/lib/media";
import { ExternalLink, FileClock } from "lucide-react";

/* Confirm before anything that spends credits or writes externally (plan §3).
   Approve / send-to-review stay confirmation-free: both are reversible. */
export const CONFIRM = {
  stageImages: "Make the pictures now? This uses your image credits.",
  regenerate: "Make this picture again? This uses your image credits.",
};

/* The gate rule itself (thresholds + SEO-09 cap) lives in lib/scores.ts, mirrored from lib/eval_gate.py. */
export const SUB_SCORES = ["accuracy", "depth", "seo", "voice", "originality", "citability"] as const;

export function str(v: unknown): string {
  return typeof v === "string" ? v : "";
}

export function ActionForm({
  action,
  id,
  extra,
  className,
  confirmMessage,
  pendingLabel,
  children,
}: {
  action: (formData: FormData) => Promise<void>;
  id: number;
  extra?: Record<string, string>;
  className: string;
  confirmMessage?: string;
  pendingLabel?: string;
  children: React.ReactNode;
}) {
  return (
    <form action={action}>
      <input type="hidden" name="id" value={id} />
      {Object.entries(extra || {}).map(([k, v]) => (
        <input key={k} type="hidden" name={k} value={v} />
      ))}
      <PendingButton className={className} confirmMessage={confirmMessage} pendingLabel={pendingLabel}>
        {children}
      </PendingButton>
    </form>
  );
}

/* ── scores ────────────────────────────────────────────────────────────── */

const SCORE_LABELS: Record<string, string> = {
  accuracy: "Facts",
  depth: "Detail",
  seo: "Search readiness",
  voice: "Writing voice",
  originality: "Originality",
  citability: "Easy to quote",
};

export function ScoreBar({ value, floor }: { value: number; floor?: number }) {
  const pct = Math.max(0, Math.min(100, value));
  return (
    <div className="relative h-1.5 w-full overflow-hidden rounded-full bg-surface">
      <div className="h-full rounded-full bg-accent/70" style={{ width: `${pct}%` }} />
      {floor ? (
        <span
          className="absolute top-0 h-full w-px bg-gold/90"
          style={{ left: `${floor}%` }}
          title={`needs ${floor}`}
        />
      ) : null}
    </div>
  );
}

export function ScoresCard({
  overall,
  subs,
  subsPresent,
}: {
  overall: number | null;
  subs: { k: string; v: number | null }[];
  subsPresent: boolean;
}) {
  if (overall === null) return null;
  return (
    <details id="scores" className="rounded-xl border border-line bg-card p-4">
      <summary className="touch-h cursor-pointer text-sm text-ink-dim">Quality score details</summary>
      <div className="mt-3 space-y-4">
        <div>
          <div className="flex items-baseline justify-between gap-3">
            <span className="text-2xl font-semibold text-ink">{overall}</span>
            <span className="text-xs text-ink-faint">out of 100, {PUBLISH_THRESHOLD} or more is needed</span>
          </div>
          <div className="mt-2">
            <ScoreBar value={overall} floor={PUBLISH_THRESHOLD} />
          </div>
        </div>
        {subsPresent ? (
          <ul className="space-y-3">
            {subs.map((s) => (
              <li key={s.k}>
                <div className="mb-1 flex items-center justify-between gap-3 text-xs">
                  <span className="text-ink-dim">{SCORE_LABELS[s.k] || s.k}</span>
                  <span className="font-mono text-ink-faint">{s.v?.toFixed(0)}</span>
                </div>
                <ScoreBar value={s.v ?? 0} floor={SUB_SCORE_FLOOR} />
              </li>
            ))}
            <li className="pt-1 text-[11px] text-ink-faint">Each part needs {SUB_SCORE_FLOOR} or more.</li>
          </ul>
        ) : null}
      </div>
    </details>
  );
}

/* ── live post vs local (published articles) ───────────────────────────── */

export function Pane({ label, note, body }: { label: string; note?: string; body: string }) {
  return (
    <div className="min-w-0">
      <p className="mb-1.5 text-xs font-medium text-ink-dim">
        {label} {note ? <span className="font-normal text-ink-faint">({note})</span> : null}
      </p>
      <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-page p-3 font-mono text-[11px] leading-5 text-ink-faint">
        {body}
      </pre>
    </div>
  );
}

export function LivePostCard({
  wpPostId,
  wpUrl,
  markdown,
  words,
  lastEditAt,
  livePost,
  liveError,
}: {
  wpPostId: number;
  wpUrl: string;
  markdown: string;
  words: number;
  lastEditAt: string;
  livePost: WpPostReadback | null;
  liveError: string;
}) {
  return (
    <SectionCard
      title={`Your text and the post on WordPress (number ${wpPostId})`}
      right={
        wpUrl ? (
          <a
            href={wpUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
          >
            Open the post <ExternalLink className="h-3 w-3" aria-hidden />
          </a>
        ) : undefined
      }
    >
      {liveError ? (
        <div className="mb-3">
          <Alert tone="warn">
            Could not read the post from your WordPress site. Check the connection in the site settings.
            <details className="mt-1">
              <summary className="cursor-pointer text-xs">What went wrong</summary>
              <span className="mt-1 block break-words font-mono text-[11px]">{liveError}</span>
            </details>
          </Alert>
        </div>
      ) : null}
      {livePost ? (
        <p className="mb-3 font-mono text-[11px] text-ink-faint">
          On WordPress: {livePost.status}
          {livePost.modified ? `, changed ${livePost.modified.slice(0, 19).replace("T", " ")}` : ""}
        </p>
      ) : null}
      <div className="grid gap-3 md:grid-cols-2">
        <Pane
          label="Your text here"
          note={`${words} words${lastEditAt ? `, last edit ${lastEditAt}` : ", never edited"}`}
          body={markdown || "Nothing yet"}
        />
        <Pane
          label="On WordPress"
          note="as WordPress stores it"
          body={livePost ? livePost.content_raw : "Not available. Check the WordPress connection in the site settings."}
        />
      </div>
      <p className="mt-3 text-[11px] leading-5 text-ink-faint">
        Edits here do not change the post on your site until you press{" "}
        <span className="text-ink-dim">{wpUrl ? "Update the live post" : "Update the draft"}</span>.
      </p>
    </SectionCard>
  );
}

/* ── media tab ─────────────────────────────────────────────────────────── */

export function MediaPanel({ articleId, images, busy }: { articleId: number; images: MediaImage[]; busy: boolean }) {
  return (
    <SectionCard title={`Images (${images.length})`}>
      {images.length === 0 ? (
        <div className="space-y-3">
          <p className="text-sm leading-6 text-ink-dim">
            No pictures yet. They are made when the article is written, and again at publishing if any are missing.
          </p>
          {busy ? null : (
            <ActionForm
              action={stageImagesAction}
              id={articleId}
              className={`${BTN_GOLD} touch-h`}
              confirmMessage={CONFIRM.stageImages}
              pendingLabel="Making pictures…"
            >
              Make the pictures
            </ActionForm>
          )}
        </div>
      ) : (
        <>
          <p className="mb-3 text-sm leading-6 text-ink-dim">
            These pictures go with the article. Do not like one? Make it again. This uses your image credits.
          </p>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {images.map((img, i) => {
              const name = typeof img.path === "string" ? (img.path.split(/[\\/]/).pop() ?? "") : "";
              return (
                <MediaCard
                  key={`${img.slot || "img"}-${i}`}
                  articleId={articleId}
                  image={img}
                  extra={
                    name ? (
                      <form action={regenerateImageAction}>
                        <input type="hidden" name="id" value={articleId} />
                        <input type="hidden" name="name" value={name} />
                        <PendingButton
                          className={`${BTN_GOLD} w-full`}
                          confirmMessage={CONFIRM.regenerate}
                          pendingLabel="Making picture…"
                        >
                          Make this picture again
                        </PendingButton>
                      </form>
                    ) : null
                  }
                />
              );
            })}
          </div>
        </>
      )}
    </SectionCard>
  );
}

/* ── SEO & meta tab ────────────────────────────────────────────────────── */

export function SerpPreview({ article }: { article: ArticleDetail }) {
  const title = article.seo?.title || article.title || "";
  const url = article.url || (article.slug ? `/${article.slug}` : "");
  const desc = article.seo?.description || article.excerpt || "";
  const focus = str(article.seo?.focus_keyword);
  const longTitle = title.length > 60;
  const longDesc = desc.length > 160;
  return (
    <SectionCard title="How it can look in search results">
      <div className="rounded-lg border border-line bg-surface/50 px-4 py-3">
        <p className={`truncate text-base ${longTitle ? "text-amber-700 dark:text-amber-300" : "text-sky-700 dark:text-sky-300"}`}>
          {title || "No title yet"}
        </p>
        <p className="mt-0.5 truncate text-xs text-emerald-700 dark:text-emerald-300/90">{url || "No page link yet"}</p>
        <p className={`mt-1 line-clamp-2 text-xs leading-5 ${longDesc ? "text-amber-700 dark:text-amber-300/90" : "text-ink-dim"}`}>
          {desc || "No description yet. The summary is used instead."}
        </p>
      </div>
      <div className="mt-2 flex flex-wrap gap-4 text-xs text-ink-faint">
        <span className={longTitle ? "text-amber-700 dark:text-amber-300" : undefined}>
          Title: {title.length} of 60 characters{longTitle ? " (too long)" : ""}
        </span>
        <span className={longDesc ? "text-amber-700 dark:text-amber-300" : undefined}>
          Description: {desc.length} of 160 characters{longDesc ? " (too long)" : ""}
        </span>
        {focus ? <span>Main keyword: “{focus}”</span> : null}
      </div>
    </SectionCard>
  );
}

export function FieldRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-1 border-b border-line/60 py-2.5 last:border-b-0 sm:grid-cols-[150px_1fr]">
      <dt className="text-xs text-ink-faint">{label}</dt>
      <dd className="min-w-0 break-words text-xs text-ink-dim">{children}</dd>
    </div>
  );
}

/* ── activity tab ──────────────────────────────────────────────────────── */

const EVENTS: Record<string, string> = {
  "article.approve": "Approved",
  "article.needs_review": "Sent back to review",
  "article.gate_blocked": "Approval stopped: points to fix",
  "article.publish": "Published",
  "article.edit": "Text edited",
  "article.brief_edit": "Brief changed",
};
const eventName = (action: string) => EVENTS[action] || action.replace(/^article\./, "").replace(/[._]/g, " ");

export function ActivityPanel({ audit, costs }: { audit: LogsView["audit"]; costs: LogsView["costs"] }) {
  return (
    <div className="space-y-4">
      <SectionCard
        title={`What happened (${audit.length})`}
        right={
          <Link href="/logs" className="text-xs text-accent hover:underline">
            All history →
          </Link>
        }
      >
        {audit.length === 0 ? (
          <p className="text-sm text-ink-faint">Nothing has happened to this article yet.</p>
        ) : (
          <ul className="space-y-1.5">
            {audit.map((a) => (
              <li key={a.id} className="overflow-hidden rounded-lg border border-line/60 bg-page/40">
                <details>
                  <summary className="touch-h flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-xs">
                    <FileClock className="h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden />
                    <span className="whitespace-nowrap text-ink-faint">
                      {a.created_at ? a.created_at.slice(0, 19).replace("T", " ") : "No date"}
                    </span>
                    <span className={actionColor(a.action)}>{eventName(a.action)}</span>
                  </summary>
                  <pre className="max-h-64 overflow-auto border-t border-line/60 px-3 py-2 font-mono text-[11px] leading-5 text-ink-faint">
                    {JSON.stringify(a.payload, null, 2)}
                  </pre>
                </details>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      <SectionCard title={`What it cost (${costs.length})`}>
        {costs.length === 0 ? (
          <p className="text-sm text-ink-faint">No costs are recorded for this article.</p>
        ) : (
          <ul className="space-y-1.5">
            {costs.map((c) => (
              <li
                key={c.id}
                title={JSON.stringify(c.detail)}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-line/60 bg-page/40 px-3 py-2 text-xs"
              >
                <span className="whitespace-nowrap text-ink-faint">
                  {c.created_at ? c.created_at.slice(0, 19).replace("T", " ") : "No date"}
                </span>
                <span className="rounded-full border border-line px-2 py-0.5 text-[11px] text-ink-dim">{c.kind}</span>
                <span className="font-mono text-gold">{fmtCost(c.amount_usd)}</span>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>
    </div>
  );
}
/* Header block — title + identity strip + per-status header actions. Kept a
   local component so the page body above stays readable. */
export function PageHeaderLike({
  article,
  shownStatus,
  siteSlug,
  siteName,
  keyword,
  words,
  editCount,
  headerActions,
}: {
  article: ArticleDetail;
  /** "failed" when the site refused the post, whatever the stored status says. */
  shownStatus: string;
  siteSlug: string;
  siteName: string;
  keyword: string;
  words: number;
  editCount: number;
  headerActions: React.ReactNode;
}) {
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight text-ink">{article.title || `#${article.id}`}</h1>
          <p className="mt-1 text-sm text-ink-dim">
            #{article.id}
            {siteName ? ` · ${siteName}` : ""}
            {keyword ? ` · “${keyword}”` : ""}
          </p>
        </div>
        {headerActions ? <div className="flex flex-wrap items-center gap-2">{headerActions}</div> : null}
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-line pb-4">
        <Pill status={shownStatus} />
        {words > 0 ? (
          <>
            <span className="font-mono text-xs text-ink-faint">{words} words</span>
            <span className="font-mono text-xs text-ink-faint">
          {normalizeScores(article.scores as Record<string, unknown> | null).overall !== null
            ? `score ${fmtScore(normalizeScores(article.scores as Record<string, unknown> | null).overall!)}`
            : "no score"}
        </span>
        {article.cost_usd ? (
          <span className="font-mono text-xs text-ink-faint">cost {fmtCost(article.cost_usd)}</span>
        ) : null}
          </>
        ) : null}
        {editCount > 0 ? (
          <span className="text-xs text-ink-faint">
            edited {editCount} time{editCount === 1 ? "" : "s"}
          </span>
        ) : null}
        <Link href="/articles" className="ml-auto text-xs text-ink-faint hover:text-ink-dim">
          ← All articles
        </Link>
      </div>
    </>
  );
}
