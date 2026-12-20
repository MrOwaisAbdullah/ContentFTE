/* Presentational pieces of the article page (CON-12): split out of page.tsx so the page keeps only data
   loading and layout. */
import Link from "next/link";
import {
  ArticleDetail,
  LogsView,
  WpPostReadback,
} from "@/lib/engine";
import {
  regenerateImageAction,
} from "@/actions/articles";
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
import { CircleCheck, ExternalLink, FileClock, Info, TriangleAlert } from "lucide-react";

/* Confirm before anything that spends credits or writes externally (plan §3).
   Approve / send-to-review stay confirmation-free: both are reversible. */
export const CONFIRM = {
  generate: "Generate content now? It spends LLM credits for this article.",
  stageImages: "Stage images now? It spends image-generation credits.",
  regenerate:
    "Regenerate this image? It re-runs generation for this slot and spends image credits.",
  publishDraft:
    "Publish this article? WordPress sites get the post pushed (draft mode); custom sites flip to published and re-pull the payload.",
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

/* ── checklist (plan §5: each row links to its evidence) ───────────────── */

export type ChecklistTier = "pass" | "warn" | "info";
export type ChecklistRow = { key: string; label: string; value: string; tier: ChecklistTier; href?: string };

const TIER_STYLE: Record<ChecklistTier, { icon: typeof CircleCheck; cls: string }> = {
  pass: { icon: CircleCheck, cls: "text-emerald-400" },
  warn: { icon: TriangleAlert, cls: "text-amber-400" },
  info: { icon: Info, cls: "text-ink-faint" },
};

export function Checklist({ rows }: { rows: ChecklistRow[] }) {
  return (
    <SectionCard title="Approve checklist">
      <ul className="space-y-3.5">
        {rows.map((row) => {
          const { icon: Icon, cls } = TIER_STYLE[row.tier];
          return (
            <li key={row.key} className="flex gap-2.5 text-xs">
              <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${cls}`} aria-hidden />
              <div className="min-w-0">
                <p className="font-medium text-ink">{row.label}</p>
                <p className="mt-0.5 leading-5 text-ink-dim">{row.value}</p>
                {row.href ? (
                  <Link href={row.href} className="mt-1 inline-block text-accent hover:underline">
                    see evidence →
                  </Link>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
    </SectionCard>
  );
}

/* ── scores ────────────────────────────────────────────────────────────── */

export function ScoreBar({ value, floor }: { value: number; floor?: number }) {
  const pct = Math.max(0, Math.min(100, value));
  return (
    <div className="relative h-1.5 w-full overflow-hidden rounded-full bg-surface">
      <div className="h-full rounded-full bg-accent/70" style={{ width: `${pct}%` }} />
      {floor ? (
        <span
          className="absolute top-0 h-full w-px bg-gold/90"
          style={{ left: `${floor}%` }}
          title={`gate floor ${floor}`}
        />
      ) : null}
    </div>
  );
}

export function ScoresCard({
  overall,
  subs,
  subsPresent,
  raw,
}: {
  overall: number | null;
  subs: { k: string; v: number | null }[];
  subsPresent: boolean;
  raw: Record<string, unknown>;
}) {
  return (
    <SectionCard title="Scores" id="scores">
      {overall === null ? (
        <p className="text-sm text-ink-faint">
          No eval recorded for this run. Older articles (pre-gate) may have no scores; run Generate to evaluate.
        </p>
      ) : (
        <div className="space-y-4">
          <div>
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-2xl font-semibold text-ink">{overall}</span>
              <span className="font-mono text-[11px] text-ink-faint">overall · gate ≥ {PUBLISH_THRESHOLD}</span>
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
                    <span className="text-ink-dim">{s.k}</span>
                    <span className="font-mono text-ink-faint">{s.v?.toFixed(1)}</span>
                  </div>
                  <ScoreBar value={s.v ?? 0} floor={SUB_SCORE_FLOOR} />
                </li>
              ))}
              <li className="pt-1 text-[11px] text-ink-faint">
                Gold tick = floor {SUB_SCORE_FLOOR} — every sub-score must clear it.
              </li>
            </ul>
          ) : (
            <p className="text-[11px] leading-5 text-ink-faint">
              Six sub-scores ({SUB_SCORES.join(" · ")}) weren&apos;t recorded for this run — the gate can&apos;t be
              fully re-verified from stored scores. Regenerate for a full gated report.
            </p>
          )}

          <details className="text-xs text-ink-faint">
            <summary className="cursor-pointer hover:text-ink-dim">Raw scores JSON</summary>
            <pre className="mt-2 max-h-60 overflow-auto rounded-lg border border-line bg-page p-3 text-[11px] text-ink-faint">
              {JSON.stringify(raw, null, 2)}
            </pre>
          </details>
        </div>
      )}
    </SectionCard>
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
      title={`Live post vs local — WP #${wpPostId}`}
      right={
        livePost?.url || wpUrl ? (
          <a
            href={livePost?.url || wpUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
          >
            open live post <ExternalLink className="h-3 w-3" aria-hidden />
          </a>
        ) : undefined
      }
    >
      {liveError ? (
        <div className="mb-3">
          <Alert tone="warn">Live readback unavailable — {liveError}</Alert>
        </div>
      ) : null}
      {livePost ? (
        <p className="mb-3 font-mono text-[11px] text-ink-faint">
          live: {livePost.status} · modified {livePost.modified ? livePost.modified.slice(0, 19).replace("T", " ") : "—"} ·{" "}
          {livePost.content_raw.length.toLocaleString()} chars · {livePost.categories.length} categories
        </p>
      ) : null}
      <div className="grid gap-3 md:grid-cols-2">
        <Pane
          label="Local markdown"
          note={`${words} words${lastEditAt ? ` · last edit ${lastEditAt}` : " · never edited"}`}
          body={markdown || "—"}
        />
        <Pane
          label="WordPress live"
          note="raw blocks, context=edit"
          body={livePost ? livePost.content_raw : "readback unavailable — check WP config on the engine instance"}
        />
      </div>
      <p className="mt-3 text-[11px] leading-5 text-ink-faint">
        Local edits do not touch the live post until <span className="text-ink-dim">Refresh live post</span> re-renders
        this markdown onto the existing WP post. FAQ + Article JSON-LD ride along on every refresh.
      </p>
    </SectionCard>
  );
}

/* ── media tab ─────────────────────────────────────────────────────────── */

export function MediaPanel({ articleId, images }: { articleId: number; images: MediaImage[] }) {
  return (
    <SectionCard title={`Media (${images.length})`}>
      {images.length === 0 ? (
        <p className="text-xs leading-5 text-ink-dim">
          No art staged yet. Once a draft exists, <span className="text-ink">Stage images</span> (header
          action — publishing also auto-stages) generates the featured thumbnail plus section-aware
          inline art.
        </p>
      ) : (
        <>
          <p className="mb-3 text-xs leading-5 text-ink-faint">
            Thumbnails stream through the console&apos;s engine proxy; badges come from each row&apos;s{" "}
            <code className="font-mono text-[11px]">qa</code> block (Jev style pick + VLM lanes). Staged files
            live in the engine staging dir. <span className="text-ink-dim">Regenerate</span> re-runs that one
            slot (featured, or the section an inline image is injected before) and spends image credits.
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
                          pendingLabel="Regenerating…"
                        >
                          Regenerate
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
    <SectionCard title="SERP preview">
      <div className="rounded-lg border border-line bg-surface/50 px-4 py-3">
        <p className={`truncate text-base ${longTitle ? "text-amber-300" : "text-sky-300"}`}>
          {title || "—"}
        </p>
        <p className="mt-0.5 truncate text-xs text-emerald-300/90">{url || "no URL — site base_url + slug"}</p>
        <p className={`mt-1 line-clamp-2 text-xs leading-5 ${longDesc ? "text-amber-300/90" : "text-ink-dim"}`}>
          {desc || "No meta description — the brief description or meta summary fills this on delivery."}
        </p>
      </div>
      <div className="mt-2 flex flex-wrap gap-4 font-mono text-[11px] text-ink-faint">
        <span className={longTitle ? "text-amber-300" : undefined}>title {title.length}/60</span>
        <span className={longDesc ? "text-amber-300" : undefined}>desc {desc.length}/160</span>
        {focus ? <span>focus “{focus}”</span> : null}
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

export function ActivityPanel({ audit, costs }: { audit: LogsView["audit"]; costs: LogsView["costs"] }) {
  return (
    <div className="space-y-4">
      <SectionCard
        title={`Audit rows (${audit.length})`}
        right={
          <Link href="/logs" className="text-xs text-accent hover:underline">
            all logs →
          </Link>
        }
      >
        {audit.length === 0 ? (
          <p className="text-sm text-ink-faint">No audit rows for this article yet.</p>
        ) : (
          <ul className="space-y-1.5">
            {audit.map((a) => (
              <li key={a.id} className="overflow-hidden rounded-lg border border-line/60 bg-page/40">
                <details>
                  <summary className="flex cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-xs">
                    <FileClock className="h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden />
                    <span className="whitespace-nowrap font-mono text-[11px] text-ink-faint">
                      {a.created_at ? a.created_at.slice(0, 19).replace("T", " ") : "—"}
                    </span>
                    <span className={`font-mono ${actionColor(a.action)}`}>{a.action}</span>
                    <span className="max-w-md truncate font-mono text-[11px] text-ink-faint/80">
                      {JSON.stringify(a.payload)}
                    </span>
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

      <SectionCard title={`Cost ledger (${costs.length})`}>
        {costs.length === 0 ? (
          <p className="text-sm text-ink-faint">
            No cost rows this article — legacy runs predate the ledger, or nothing billable happened yet.
          </p>
        ) : (
          <ul className="space-y-1.5">
            {costs.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-line/60 bg-page/40 px-3 py-2 text-xs">
                <span className="whitespace-nowrap font-mono text-[11px] text-ink-faint">
                  {c.created_at ? c.created_at.slice(0, 19).replace("T", " ") : "—"}
                </span>
                <span className="rounded-full border border-line px-2 py-0.5 text-[11px] text-ink-dim">{c.kind}</span>
                <span className="font-mono text-gold">{fmtCost(c.amount_usd)}</span>
                <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-ink-faint/80" title={JSON.stringify(c.detail)}>
                  {JSON.stringify(c.detail)}
                </span>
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
  siteSlug,
  keyword,
  words,
  editCount,
  headerActions,
}: {
  article: ArticleDetail;
  siteSlug: string;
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
            {siteSlug ? ` · ${siteSlug}` : ""}
            {keyword ? ` · “${keyword}”` : ""}
          </p>
        </div>
        {headerActions ? <div className="flex flex-wrap items-center gap-2">{headerActions}</div> : null}
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-line pb-4">
        <Pill status={article.status} />
        <span className="font-mono text-xs text-ink-faint">{words} words</span>
        <span className="font-mono text-xs text-ink-faint">
          {normalizeScores(article.scores as Record<string, unknown> | null).overall !== null
            ? `overall ${fmtScore(normalizeScores(article.scores as Record<string, unknown> | null).overall!)}`
            : "no score"}
        </span>
        <span className="font-mono text-xs text-ink-faint">{fmtCost(article.cost_usd)}</span>
        {editCount > 0 ? (
          <span className="text-xs text-ink-faint">
            {editCount} edit{editCount === 1 ? "" : "s"} logged
          </span>
        ) : null}
        <Link href="/articles" className="ml-auto text-xs text-ink-faint hover:text-ink-dim">
          ← content pipeline
        </Link>
      </div>
    </>
  );
}
