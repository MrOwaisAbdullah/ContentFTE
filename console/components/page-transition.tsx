"use client";

// Wraps the page content while a navigation is pending (plan F.21/F.22):
// previous results stay on screen dimmed and a small "Updating" badge is
// announced. The shell (sidebar/topbar) stays crisp.

import type { ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { useNavPending } from "./nav-progress";

export function PageTransition({ children }: { children: ReactNode }) {
  const pending = useNavPending();
  return (
    <div className="relative min-w-0">
      <div
        aria-busy={pending || undefined}
        className={`min-w-0 transition-opacity duration-150 ${
          pending ? "pointer-events-none opacity-60" : "opacity-100"
        }`}
      >
        {children}
      </div>
      {pending ? (
        <div
          role="status"
          aria-live="polite"
          className="pointer-events-none fixed left-1/2 top-20 z-40 -translate-x-1/2"
        >
          <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-lowest px-3 py-1 font-mono text-[11px] font-medium text-ink-dim shadow-lg shadow-black/20">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" aria-hidden />
            Updating…
          </span>
        </div>
      ) : null}
    </div>
  );
}
