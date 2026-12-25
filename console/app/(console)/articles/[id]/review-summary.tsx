/* What the reviewer found, inside the approval card: verdict, six scores, and the proof one click away. */
import { CircleCheck, TriangleAlert } from "lucide-react";
import { reviewView, type ReviewRaw } from "@/lib/review";

const SUMMARY = "touch-h cursor-pointer text-sm text-ink-dim";

export function ReviewSummary({ review }: { review: ReviewRaw | null | undefined }) {
  const v = reviewView(review);
  if (!v) return null;
  const Icon = v.tone === "good" ? CircleCheck : TriangleAlert;
  const color = v.tone === "good" ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600 dark:text-amber-400";
  return (
    <div className="space-y-3 border-t border-line/60 pt-3">
      <div className="flex items-start gap-2">
        <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${color}`} aria-hidden />
        <div className="min-w-0">
          <p className="text-sm font-semibold text-ink">{v.headline}</p>
          <p className="break-words text-sm text-ink-dim">{v.detail}</p>
        </div>
      </div>
      {v.summary ? <p className="max-w-prose break-words text-sm leading-6 text-ink">{v.summary}</p> : null}

      {v.scores.length ? (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-3">
          {v.scores.map((s) => (
            <div key={s.key} className="flex items-baseline justify-between gap-2 border-b border-line/60 py-1">
              <dt className="min-w-0 text-sm text-ink-dim">{s.name}</dt>
              <dd className={`font-mono text-sm tabular-nums ${s.low ? "font-semibold text-amber-700 dark:text-amber-400" : "text-ink"}`}>
                {s.value}
                {s.low ? <span className="sr-only"> (too low)</span> : null}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}

      {v.fixes.length ? (
        <details>
          <summary className={SUMMARY}>Changes asked for ({v.fixes.length})</summary>
          <ol className="mt-2 list-decimal space-y-3 pl-5">
            {v.fixes.map((f, i) => (
              <li key={`${i}-${f.change}`} className="text-sm leading-6">
                <p className="break-words font-medium text-ink">{f.change}</p>
                <p className="break-words text-ink-dim">
                  {f.name}: {f.seen}
                </p>
              </li>
            ))}
          </ol>
        </details>
      ) : null}

      {v.scores.some((s) => s.reason) ? (
        <details>
          <summary className={SUMMARY}>Why these scores</summary>
          <ul className="mt-2 space-y-3">
            {v.scores
              .filter((s) => s.reason)
              .map((s) => (
                <li key={s.key} className="text-sm leading-6">
                  <p className="break-words text-ink">
                    <span className="font-medium">
                      {s.name}, {s.value}:
                    </span>{" "}
                    {s.reason}
                  </p>
                  {s.quote ? <q className="break-words text-ink-dim">{s.quote}</q> : null}
                </li>
              ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}
