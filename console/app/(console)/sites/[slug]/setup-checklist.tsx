import Link from "next/link";
import { ArrowRight, Check, CircleCheck } from "lucide-react";
import type { SiteSetup } from "@/lib/engine";
import { Alert, BTN_GHOST, BTN_PRIMARY, SectionCard } from "@/lib/ui";
import { setupView, type StepState } from "./setup-steps";

const STATE_LABEL: Record<StepState, string> = { done: "Done", next: "Next", todo: "To do", optional: "Optional" };

export function SetupChecklist({ setup, slug }: { setup: SiteSetup | null; slug: string }) {
  if (!setup) {
    return <Alert tone="warn">The setup steps could not be loaded. Reload the page to try again.</Alert>;
  }
  const view = setupView(setup, slug);
  const progress = `${view.done} of ${view.total} done`;

  if (view.complete) {
    return (
      <p className="flex items-center gap-2 rounded-xl border border-line bg-card px-4 py-3 text-sm text-ink">
        <CircleCheck className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden />
        Setup complete: {progress}.
      </p>
    );
  }

  return (
    <SectionCard id="setup" title="Setup" right={
      <span className="flex items-center gap-3 text-xs text-ink-dim">
        {progress}
        <Link href={`/sites/${encodeURIComponent(slug)}/setup`} className={`touch-h ${BTN_PRIMARY}`}>Continue setup</Link>
      </span>
    }>
      <div
        role="progressbar"
        aria-label="Setup progress"
        aria-valuemin={0}
        aria-valuemax={view.total}
        aria-valuenow={view.done}
        aria-valuetext={progress}
        className="h-1.5 overflow-hidden rounded-full bg-surface"
      >
        <div className="h-full rounded-full bg-accent" style={{ width: `${(view.done / view.total) * 100}%` }} />
      </div>
      <ol className="mt-3 space-y-2">
        {view.items.map((item, i) => (
          <li
            key={item.key}
            aria-current={item.state === "next" ? "step" : undefined}
            className={`flex flex-col gap-3 rounded-lg border p-3 sm:flex-row sm:items-center ${
              item.state === "next" ? "border-accent bg-accent/10" : "border-line"
            }`}
          >
            <div className="flex min-w-0 flex-1 items-start gap-3">
              <span
                aria-hidden
                className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line font-mono text-xs text-ink-dim"
              >
                {item.state === "done" ? <Check className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" /> : i + 1}
              </span>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-ink">
                  {item.title}
                  <span className="ml-2 rounded-full border border-line px-2 py-0.5 text-[11px] font-medium text-ink-dim">
                    {STATE_LABEL[item.state]}
                  </span>
                </p>
                <p className="mt-0.5 text-xs text-ink-dim">{item.why}</p>
              </div>
            </div>
            {item.state !== "done" ? (
              <Link
                href={item.href}
                className={`touch-h shrink-0 ${BTN_GHOST}`}
              >
                {item.action}
                <ArrowRight className="h-3.5 w-3.5" aria-hidden />
              </Link>
            ) : (
              <Link href={item.href} className="touch-h inline-flex shrink-0 items-center text-xs text-accent hover:underline">
                {item.key === "first_article" ? "Write another" : "Change"}
                <span className="sr-only">: {item.title}</span>
              </Link>
            )}
          </li>
        ))}
      </ol>
    </SectionCard>
  );
}
