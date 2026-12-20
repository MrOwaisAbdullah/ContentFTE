"use client";

// `<details>` that remembers whether it was open across filter changes and
// remounts (plan F.26). Keyed without the query string so the same row keeps
// its state when a status/kind filter is applied. Reads storage in an effect,
// so server and client first render agree (closed).

import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { usePathname } from "next/navigation";

const PREFIX = "console-details:";

export function PersistedDetails({
  id,
  className,
  defaultOpen = false,
  children,
}: {
  /** Stable per-row key (e.g. `brief:42`). */
  id: string;
  className?: string;
  defaultOpen?: boolean;
  /** Include the `<summary>` and the expandable content. */
  children: ReactNode;
}) {
  const pathname = usePathname();
  const ref = useRef<HTMLDetailsElement>(null);
  const storageKey = `${PREFIX}${pathname}:${id}`;

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    try {
      const saved = window.sessionStorage.getItem(storageKey);
      if (saved === "1") el.open = true;
      else if (saved === "0") el.open = false;
    } catch {
      // storage may be unavailable (private mode) — default state is fine
    }
  }, [storageKey]);

  return (
    <details
      ref={ref}
      className={className}
      open={defaultOpen || undefined}
      onToggle={(event) => {
        try {
          window.sessionStorage.setItem(storageKey, event.currentTarget.open ? "1" : "0");
        } catch {
          // ignore
        }
      }}
    >
      {children}
    </details>
  );
}
