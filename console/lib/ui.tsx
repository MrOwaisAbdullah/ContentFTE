import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import { CircleCheck, CircleX, Inbox, Info, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { statusLabel } from "./status-label";

export { statusLabel };

export function PageHeader({
  title,
  sub,
  right,
  eyebrow,
  meta,
  className = "",
}: {
  title: string;
  sub?: ReactNode;
  right?: ReactNode;
  /** Small mono kicker above the title (section / cluster context). */
  eyebrow?: string;
  /** Quiet metadata row below the subtitle (counts, freshness, status). */
  meta?: ReactNode;
  className?: string;
}) {
  return (
    <header
      className={`flex flex-col gap-4 border-b border-line/70 pb-5 sm:flex-row sm:items-end sm:justify-between ${className}`}
    >
      <div className="min-w-0 space-y-1.5">
        {eyebrow ? (
          <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-ink-faint">
            {eyebrow}
          </p>
        ) : null}
        <h1 className="font-headline text-2xl font-bold tracking-tight text-ink lg:text-[28px]">
          {title}
        </h1>
        {sub ? <div className="max-w-3xl text-[13px] leading-relaxed text-ink-dim">{sub}</div> : null}
        {meta ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-0.5 font-mono text-[11px] text-ink-faint">
            {meta}
          </div>
        ) : null}
      </div>
      {right ? <div className="flex shrink-0 flex-wrap items-center gap-2.5">{right}</div> : null}
    </header>
  );
}

export function SectionCard({
  title,
  right,
  children,
  className = "",
  id,
}: {
  title?: string;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
  /** Anchor target (checklist rows link to their evidence) — scroll-margined
      for the sticky topbar. */
  id?: string;
}) {
  return (
    <section id={id} className={`scroll-mt-24 rounded-xl border border-line bg-card p-5 ${className}`}>
      {title ? (
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-medium text-ink-dim">{title}</h2>
          {right}
        </div>
      ) : null}
      {children}
    </section>
  );
}

/* Status pill — color never carries meaning alone: dot + label.
   Scale: drafted=slate · briefed=sky · generated=violet · approved=gold ·
   needs_review=rose · published=emerald (docs/console-dashboard-plan.md §3). */
const STATUS_STYLES: Record<string, { dot: string; text: string; ring: string }> = {
  drafted: { dot: "bg-slate-400", text: "text-slate-700 dark:text-slate-300 font-mono", ring: "border-line bg-surface-container/60" },
  briefed: { dot: "bg-sky-500", text: "text-sky-700 dark:text-sky-300 font-mono", ring: "border-sky-500/30 bg-sky-500/10" },
  generated: { dot: "bg-primary-container animate-pulse", text: "text-primary-container font-semibold font-mono", ring: "border-primary-container/30 bg-primary-container/10 shadow-[0_0_8px_rgba(242,100,58,0.15)]" },
  approved: { dot: "bg-emerald-500", text: "text-emerald-700 dark:text-emerald-400 font-semibold font-mono", ring: "border-emerald-500/30 bg-emerald-500/10 shadow-[0_0_8px_rgba(16,185,129,0.12)]" },
  needs_review: { dot: "bg-rose-500", text: "text-rose-700 dark:text-rose-400 font-semibold font-mono", ring: "border-rose-500/30 bg-rose-500/10 shadow-[0_0_8px_rgba(239,68,68,0.12)]" },
  failed: { dot: "bg-rose-500", text: "text-rose-700 dark:text-rose-400 font-semibold font-mono", ring: "border-rose-500/30 bg-rose-500/10 shadow-[0_0_8px_rgba(239,68,68,0.12)]" },
  wp_draft: { dot: "bg-amber-500", text: "text-amber-700 dark:text-amber-400 font-semibold font-mono", ring: "border-amber-500/30 bg-amber-500/10" },
  not_sent: { dot: "bg-rose-500", text: "text-rose-700 dark:text-rose-400 font-semibold font-mono", ring: "border-rose-500/30 bg-rose-500/10" },
  published: { dot: "bg-emerald-500", text: "text-emerald-700 dark:text-emerald-400 font-semibold font-mono", ring: "border-emerald-500/30 bg-emerald-500/10 shadow-[0_0_8px_rgba(16,185,129,0.12)]" },
};

const FALLBACK_STATUS = { dot: "bg-slate-400", text: "text-slate-700 dark:text-slate-300 font-mono", ring: "border-line bg-surface-container/60" };

export function statusStyle(status: string) {
  const key = Object.keys(STATUS_STYLES).find(
    (k) => status === k || (k === "briefed" && status.startsWith("brief")),
  );
  return key ? STATUS_STYLES[key] : FALLBACK_STATUS;
}

/** `label`: other words for the same status, when the list is not about articles. */
export function Pill({ status, label }: { status: string; label?: string }) {
  const s = statusStyle(status);
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium ${s.ring}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${s.dot}`} aria-hidden />
      <span className={s.text}>{label ?? statusLabel(status)}</span>
    </span>
  );
}

/* Alerts — one component for the err / success / started banners. */
const ALERT_TONES: Record<"error" | "success" | "info" | "warn", { box: string; text: string; icon: LucideIcon }> = {
  error: { box: "border-rose-200 bg-rose-50/80 dark:border-rose-900/60 dark:bg-rose-950/40", text: "text-rose-800 dark:text-rose-300", icon: CircleX },
  success: { box: "border-emerald-200 bg-emerald-50/80 dark:border-emerald-900/60 dark:bg-emerald-950/40", text: "text-emerald-800 dark:text-emerald-300", icon: CircleCheck },
  warn: { box: "border-amber-200 bg-amber-50/80 dark:border-amber-900/60 dark:bg-amber-950/40", text: "text-amber-800 dark:text-amber-300", icon: TriangleAlert },
  info: { box: "border-line bg-surface/60", text: "text-ink-dim", icon: Info },
};

export function Alert({ tone = "info", children }: { tone?: "error" | "success" | "info" | "warn"; children: ReactNode }) {
  const t = ALERT_TONES[tone];
  const Icon = t.icon;
  return (
    <div className={`flex items-start gap-2 rounded-lg border px-4 py-3 text-sm ${t.box} ${t.text}`}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

/* Empty states always point somewhere (plan finding F7). */
export function Empty({
  title,
  hint,
  cta,
  icon: Icon = Inbox,
}: {
  title: string;
  hint?: string;
  cta?: { href: string; label: string };
  icon?: LucideIcon;
}) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-line bg-card/40 px-6 py-12 text-center">
      <span className="flex h-10 w-10 items-center justify-center rounded-lg border border-line bg-surface text-ink-faint">
        <Icon className="h-5 w-5" aria-hidden />
      </span>
      <div>
        <p className="text-sm font-medium text-ink">{title}</p>
        {hint ? <p className="mt-1 max-w-md text-xs text-ink-dim">{hint}</p> : null}
      </div>
      {cta ? (
        <Link
          href={cta.href}
          className="rounded-md bg-accent-strong px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent"
        >
          {cta.label}
        </Link>
      ) : null}
    </div>
  );
}

/* Button class recipes (plain buttons rendered server-side). */
export const BTN =
  "inline-flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50";
export const BTN_GHOST = `${BTN} border border-line bg-page text-ink-dim hover:border-ink-faint hover:text-ink`;
export const BTN_PRIMARY = `${BTN} bg-accent-strong text-white hover:bg-accent`;
export const BTN_GOLD = `${BTN} bg-gold text-white hover:bg-amber-500`;
export const BTN_DANGER = `${BTN} border border-rose-300 dark:border-rose-900 bg-rose-50 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 hover:bg-rose-100 dark:hover:bg-rose-950/70`;

/* Formatters — plan finding F4: zeros are “—”, real money keeps 4 decimals. */
export function fmtCost(v: number | null | undefined): string {
  if (v == null) return "—";
  const n = Number(v);
  if (!Number.isFinite(n)) return "—";
  return n === 0 ? "—" : `$${n.toFixed(4)}`;
}

export function fmtScore(v: number | null | undefined, digits = 1): string {
  if (v == null) return "—";
  const n = Number(v);
  return Number.isFinite(n) ? n.toFixed(digits) : "—";
}

export function fmtDate(v: string | null | undefined): string {
  return v ? String(v).slice(0, 10) : "—";
}

/* Relative "when" for run history / last-run badges (console Wave 5).
   Engine timestamps: ISO with offset when aware, but SQLite round-trips
   `created_at` as naive — and the engine stores UTC — so pin naive strings. */
export function fmtAgo(v: string | null | undefined): string {
  if (!v) return "—";
  const raw = String(v).replace(" ", "T");
  const t = Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(raw) ? raw : `${raw}Z`);
  if (!Number.isFinite(t)) return "—";
  const s = Math.floor((Date.now() - t) / 1000);
  if (s < 5) return "just now";
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

/* audit_log action hues (Logs + article Activity tab) so rows scan (plan F4).
   Paired light/dark steps so every action stays legible on chalk and graphite. */
export function actionColor(action: string): string {
  if (action.startsWith("usage.")) return "text-amber-700 dark:text-amber-300";
  if (action.startsWith("stage.")) return "text-violet-700 dark:text-violet-300";
  if (action.startsWith("article.publish") || action.startsWith("publish")) return "text-emerald-700 dark:text-emerald-300";
  if (action.startsWith("article.approve")) return "text-gold";
  if (action.startsWith("article.needs_review")) return "text-rose-700 dark:text-rose-300";
  return "text-sky-700 dark:text-sky-300";
}

/* Health findings tiering (plan finding F4): engine `critical` checks are
   failures; connection/probe breaks are warnings; the rest (WP env not set,
   empty queue hints, engine-generated sitemap notes) is configuration info —
   not red. */
export type CheckTier = "fail" | "warn" | "info";

export function checkTier(line: string): CheckTier {
  if (/(ConnectionError|unreachable|failed|timed out|Connection aborted)/i.test(line)) return "warn";
  return "info";
}
