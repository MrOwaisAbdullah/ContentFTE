"use client";

// Retry button for load-error states (plan F.28): refreshes the current route
// and shows pending feedback while the server re-renders.

import { useTransition } from "react";
import { useRouter } from "next/navigation";
import { RefreshCw } from "lucide-react";
import { startNavProgress } from "./nav-progress";

export function RetryButton({
  label = "Try again",
  className = "",
}: {
  label?: string;
  className?: string;
}) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();

  return (
    <button
      type="button"
      disabled={pending}
      aria-busy={pending || undefined}
      onClick={() => {
        startTransition(() => {
          startNavProgress("retry");
          router.refresh();
        });
      }}
      className={
        className ||
        "inline-flex items-center gap-1.5 rounded-lg bg-accent-strong px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-accent disabled:cursor-not-allowed disabled:opacity-60 touch-h"
      }
    >
      <RefreshCw className={`h-3.5 w-3.5 ${pending ? "animate-spin" : ""}`} aria-hidden />
      {pending ? "Trying…" : label}
    </button>
  );
}
