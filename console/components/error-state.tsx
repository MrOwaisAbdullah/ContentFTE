import { CircleX } from "lucide-react";
import { RetryButton } from "./retry-button";

/**
 * Consistent load-error state with a "Try again" action (plan F.28).
 * `message` is the engine/client error text; it is rendered as plain text.
 */
export function ErrorState({
  title = "Couldn't load this data",
  message,
  hint = "The engine instance may be down, slow, or rejecting the request. Nothing was changed.",
}: {
  title?: string;
  message: string;
  hint?: string;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col items-center gap-3 rounded-xl border border-rose-200 bg-rose-50/70 px-6 py-10 text-center dark:border-rose-900/60 dark:bg-rose-950/30"
    >
      <span
        className="flex h-10 w-10 items-center justify-center rounded-xl bg-rose-500/10 text-rose-500 dark:text-rose-400"
        aria-hidden
      >
        <CircleX className="h-5 w-5" />
      </span>
      <div className="space-y-1">
        <p className="text-sm font-semibold text-ink">{title}</p>
        <p className="mx-auto max-w-md break-words text-xs leading-relaxed text-ink-dim">{message}</p>
        <p className="mx-auto max-w-md text-[11px] leading-relaxed text-ink-faint">{hint}</p>
      </div>
      <RetryButton />
    </div>
  );
}
