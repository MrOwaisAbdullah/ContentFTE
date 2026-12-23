// The numbered steps above a guided flow (site setup, new article). Server- and client-safe.
import Link from "next/link";
import { Check } from "lucide-react";

export interface RailStep {
  key: string;
  label: string;
  done?: boolean;
  /** A link when the step can be opened directly. */
  href?: string;
  onSelect?: () => void;
}

export function StepRail({ steps, current, label }: { steps: RailStep[]; current: string; label: string }) {
  const at = Math.max(0, steps.findIndex((s) => s.key === current));
  return (
    <nav aria-label={label} className="space-y-2">
      <p className="text-xs font-medium text-ink-dim sm:hidden">
        Step {at + 1} of {steps.length}: <span className="text-ink">{steps[at]?.label}</span>
      </p>
      <ol className="flex gap-1.5 sm:gap-2">
        {steps.map((step, i) => {
          const active = i === at;
          const body = (
            <>
              <span className={`block h-1.5 rounded-full ${active ? "bg-accent" : step.done ? "bg-emerald-500" : "bg-line"}`} />
              <span className="mt-2 hidden items-center gap-1.5 text-xs sm:flex">
                <span
                  className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border font-mono text-[11px] ${
                    active ? "border-accent bg-accent text-white" : "border-line text-ink-dim"
                  }`}
                >
                  {step.done && !active ? <Check className="h-3 w-3 text-emerald-500" aria-hidden /> : i + 1}
                </span>
                <span className={`truncate ${active ? "font-semibold text-ink" : "text-ink-dim"}`}>{step.label}</span>
              </span>
              <span className="sr-only sm:hidden">{step.label}</span>
              {step.done ? <span className="sr-only">, done</span> : null}
            </>
          );
          const cls = "block w-full rounded-md py-1 text-left";
          return (
            <li key={step.key} className="min-w-0 flex-1" aria-current={active ? "step" : undefined}>
              {step.href && !active ? (
                <Link href={step.href} className={cls}>{body}</Link>
              ) : step.onSelect && !active ? (
                <button type="button" onClick={step.onSelect} className={cls}>{body}</button>
              ) : (
                <div className={cls}>{body}</div>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
