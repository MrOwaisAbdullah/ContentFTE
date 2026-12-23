import Link from "next/link";
import type { ReactNode } from "react";
import { Glyph } from "@/components/glyph";

/* ── overview stat strip ──────────────────────────────────────────────── */

export type OverviewTone = "default" | "action" | "live";

export interface OverviewStat {
  label: string;
  /** Preformatted display value — "—" when the number is unavailable. */
  value: string;
  /** Quiet one-line context under the value. */
  hint: string;
  href: string;
  icon: string;
  tone?: OverviewTone;
  ariaLabel?: string;
}

/* Four cells share one hairline grid so the numbers scan as a single strip
   instead of four tall cards. Every cell is one link to the workspace behind
   it, so hover and keyboard focus land on the same destination. */
const STAT_COLUMNS = {
  3: "sm:grid-cols-3",
  4: "sm:grid-cols-4",
} as const;

export function OverviewStats({
  stats,
  columns = 4,
  controls,
}: {
  stats: OverviewStat[];
  /** Cells per row from the sm breakpoint up (the strip is always 2 across on phones). */
  columns?: keyof typeof STAT_COLUMNS;
  /** Controls that change these numbers (for example the time range), shown beside the heading. */
  controls?: ReactNode;
}) {
  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <h2 className="font-headline text-[14px] font-semibold text-ink">Summary</h2>
        {controls}
      </div>
      <section
        aria-label="Summary"
        className={`grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line/70 shadow-xs ${STAT_COLUMNS[columns]}`}
      >
        {stats.map((stat) => {
          const tone = stat.tone ?? "default";
          return (
            <Link
              key={stat.label}
              href={stat.href}
              aria-label={stat.ariaLabel ?? `${stat.label}: ${stat.value}. ${stat.hint}. Open.`}
              className="group relative flex min-w-0 flex-col gap-1.5 bg-surface-lowest p-4 transition-colors hover:bg-surface-low focus-visible:bg-surface-low"
            >
              <span
                aria-hidden
                className="pointer-events-none absolute inset-x-0 top-0 h-0.5 bg-primary-container opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100"
              />
              <span className="flex items-center justify-between gap-2">
                <span className="truncate font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-faint">
                  {stat.label}
                </span>
                <Glyph
                  name={stat.icon}
                  size={15}
                  className={`shrink-0 transition-colors ${
                    tone === "action"
                      ? "text-primary-container"
                      : tone === "live"
                        ? "text-tertiary"
                        : "text-ink-faint group-hover:text-primary-container"
                  }`}
                />
              </span>
              <span
                className={`font-mono text-[24px] font-bold leading-none tracking-tight tabular-nums ${
                  tone === "action" ? "text-primary-container" : "text-ink"
                }`}
              >
                {stat.value}
              </span>
              <span className="flex min-w-0 items-center gap-1.5 font-mono text-[11px] leading-tight text-ink-faint">
                {tone !== "default" ? (
                  <span
                    aria-hidden
                    className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                      tone === "action" ? "bg-primary-container" : "bg-tertiary"
                    }`}
                  />
                ) : null}
                <span className="truncate">{stat.hint}</span>
              </span>
            </Link>
          );
        })}
      </section>
    </div>
  );
}

/* ── workflow flow ────────────────────────────────────────────────────── */

export type WorkflowTone = "idle" | "live" | "action" | "unknown";

export interface WorkflowStep {
  /** 1-based position in the flow (Keywords → Publish). */
  step: number;
  label: string;
  href: string;
  /** Preformatted display value — "—" when unavailable. */
  value: string;
  hint: string;
  icon: string;
  tone?: WorkflowTone;
  ariaLabel?: string;
}

export interface WorkflowNextStep {
  /** Matches the WorkflowStep.step that should be highlighted as the next stop. */
  stepNum?: number;
  title: string;
  hint?: string;
  cta: { href: string; label: string };
  secondary?: { href: string; label: string };
  tone?: "action" | "warn" | "error";
}

const NEXT_TONE: Record<NonNullable<WorkflowNextStep["tone"]>, { band: string; badge: string }> = {
  action: {
    band: "bg-primary-container/5",
    badge: "bg-primary-container text-on-primary-container",
  },
  warn: {
    band: "bg-gold/5",
    badge: "border border-gold/30 bg-gold/10 text-gold",
  },
  error: {
    band: "bg-rose-50/80 dark:bg-rose-950/25",
    badge:
      "border border-rose-200 bg-rose-100 text-rose-700 dark:border-rose-900 dark:bg-rose-950/60 dark:text-rose-300",
  },
};

const STEP_TONE: Record<
  WorkflowTone,
  { box: string; icon: string; num: string; value: string }
> = {
  idle: {
    box: "bg-surface-lowest hover:bg-surface-low",
    icon: "text-ink-faint",
    num: "text-ink-faint",
    value: "text-ink",
  },
  live: {
    box: "bg-surface-lowest hover:bg-surface-low",
    icon: "text-tertiary",
    num: "text-ink-faint",
    value: "text-ink",
  },
  action: {
    box: "bg-primary-container/[0.06] hover:bg-primary-container/[0.11]",
    icon: "text-primary-container",
    num: "text-primary-container",
    value: "text-primary-container",
  },
  unknown: {
    box: "bg-surface-lowest hover:bg-surface-low",
    icon: "text-ink-faint",
    num: "text-ink-faint/70",
    value: "text-ink-faint",
  },
};

/* The one next step, shown first on the Home page: a single sentence and a
   primary button. Problems (red/amber) use the warn and error tones. */
export function NextStepCard({ nextStep }: { nextStep: WorkflowNextStep }) {
  const nextTone = NEXT_TONE[nextStep.tone ?? "action"];
  return (
    <section
      aria-labelledby="next-step-heading"
      className={`overflow-hidden rounded-xl border border-line shadow-xs ${nextTone.band} bg-surface-lowest`}
    >
      <div className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
        <div className="flex min-w-0 items-start gap-3">
          <span
            className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full font-mono text-[11px] font-bold ${nextTone.badge}`}
            aria-hidden
          >
            {nextStep.stepNum ? (
              String(nextStep.stepNum).padStart(2, "0")
            ) : (
              <Glyph name="arrow_forward" size={14} />
            )}
          </span>
          <div className="min-w-0">
            <h2
              id="next-step-heading"
              className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-faint"
            >
              Next step
            </h2>
            <p className="mt-0.5 text-[15px] font-semibold leading-snug text-ink">{nextStep.title}</p>
            {nextStep.hint ? (
              <p className="mt-1 text-[12.5px] leading-snug text-ink-dim">{nextStep.hint}</p>
            ) : null}
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2 sm:justify-end sm:pl-3">
          {nextStep.secondary ? (
            <Link
              href={nextStep.secondary.href}
              className="inline-flex h-9 items-center justify-center rounded-lg border border-line bg-surface-lowest px-3 font-mono text-[11px] font-medium text-ink-dim transition-colors hover:bg-surface-container hover:text-ink"
            >
              {nextStep.secondary.label}
            </Link>
          ) : null}
          <Link
            href={nextStep.cta.href}
            className="inline-flex h-9 items-center justify-center gap-1.5 rounded-lg bg-primary-container px-4 text-[13px] font-semibold text-on-primary-container shadow-xs transition-all hover:brightness-110 active:scale-[0.98]"
          >
            {nextStep.cta.label}
            <Glyph name="arrow_forward" size={14} />
          </Link>
        </div>
      </div>
    </section>
  );
}

/* The content flow in four plain steps: Plan → Write → Review → Publish.
   The step named by highlightStep gets the action tone. */
export function WorkflowFlow({
  steps,
  highlightStep,
}: {
  steps: WorkflowStep[];
  highlightStep?: number;
}) {
  return (
    <section
      aria-labelledby="workflow-heading"
      className="overflow-hidden rounded-xl border border-line bg-surface-lowest shadow-xs"
    >
      <header className="flex items-center justify-between gap-2 border-b border-line/70 px-4 py-2.5">
        <h2
          id="workflow-heading"
          className="flex items-center gap-2 font-headline text-[14px] font-semibold text-ink"
        >
          <Glyph name="conversion_path" size={17} className="text-primary-container" />
          Plan, write, review, publish
        </h2>
        <span className="hidden font-mono text-[10px] text-ink-faint sm:inline">
          Open any step to jump in
        </span>
      </header>

      <ol className="grid grid-cols-2 gap-px bg-line/70 sm:grid-cols-4">
        {steps.map((step) => {
          const isNext = highlightStep === step.step;
          const tone: WorkflowTone = isNext ? "action" : step.tone ?? "idle";
          const t = STEP_TONE[tone];
          return (
            <li key={step.step} className="flex bg-surface-lowest">
              <Link
                href={step.href}
                aria-current={isNext ? "step" : undefined}
                aria-label={
                  step.ariaLabel ??
                  `Step ${step.step}, ${step.label}: ${step.value}. ${step.hint}. Open ${step.label}.`
                }
                className={`group relative flex w-full min-w-0 flex-col gap-1 p-3 transition-colors ${t.box}`}
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="flex min-w-0 items-center gap-1.5">
                    <span
                      className={`font-mono text-[10px] font-semibold tabular-nums ${t.num}`}
                    >
                      {String(step.step).padStart(2, "0")}
                    </span>
                    <span className="truncate text-[12px] font-semibold text-ink">
                      {step.label}
                    </span>
                  </span>
                  <Glyph name={step.icon} size={15} className={`shrink-0 ${t.icon}`} />
                </span>

                <span className="flex items-baseline gap-1.5">
                  <span
                    className={`font-mono text-[22px] font-bold leading-none tracking-tight tabular-nums ${t.value}`}
                  >
                    {step.value}
                  </span>
                  {tone === "live" ? (
                    <span aria-hidden className="h-1.5 w-1.5 shrink-0 rounded-full bg-tertiary" />
                  ) : null}
                </span>

                <span className="truncate font-mono text-[10px] leading-tight text-ink-faint">
                  {step.hint}
                </span>

                {isNext ? (
                  <span
                    aria-hidden
                    className="pointer-events-none absolute inset-x-0 bottom-0 h-0.5 bg-primary-container"
                  />
                ) : null}
              </Link>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
