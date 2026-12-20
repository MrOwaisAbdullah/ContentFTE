"use client";

// Remembers the scroll position per console URL and restores it on Back/Forward
// (plan F.26). Filter/pager links pass `scroll={false}`, so those updates keep
// the current scroll position; browser history entries still remember theirs.

import { useEffect, useRef } from "react";
import { usePathname, useSearchParams } from "next/navigation";

const PREFIX = "console-scroll:";

function keyFor(pathname: string, search: string): string {
  return `${PREFIX}${pathname}${search ? `?${search}` : ""}`;
}

export function ScrollRestorer() {
  const pathname = usePathname();
  const search = useSearchParams().toString();
  const key = keyFor(pathname, search);
  const currentKey = useRef(key);
  const isPop = useRef(false);
  const restoreTimers = useRef<number[]>([]);

  // Mark popstate-driven route changes (Back / Forward) so only those restore.
  useEffect(() => {
    let resetTimer: number | undefined;
    const onPop = () => {
      isPop.current = true;
      if (resetTimer) window.clearTimeout(resetTimer);
      resetTimer = window.setTimeout(() => {
        isPop.current = false;
      }, 1200);
    };
    window.addEventListener("popstate", onPop);
    return () => {
      window.removeEventListener("popstate", onPop);
      if (resetTimer) window.clearTimeout(resetTimer);
    };
  }, []);

  // Persist the current scroll position while the user scrolls.
  useEffect(() => {
    let raf = 0;
    const save = () => {
      if (raf) return;
      raf = window.requestAnimationFrame(() => {
        raf = 0;
        try {
          window.sessionStorage.setItem(currentKey.current, String(Math.round(window.scrollY)));
        } catch {
          // storage may be unavailable
        }
      });
    };
    window.addEventListener("scroll", save, { passive: true });
    return () => {
      if (raf) window.cancelAnimationFrame(raf);
      window.removeEventListener("scroll", save);
    };
  }, []);

  // When the URL changes, save the old page's last position and restore the
  // new page's position if this was a history traversal. Dynamic pages can grow
  // after the first paint, so retry briefly if the document is still short.
  useEffect(() => {
    const previous = currentKey.current;
    if (previous === key) return;

    try {
      window.sessionStorage.setItem(previous, String(Math.round(window.scrollY)));
    } catch {
      // ignore
    }
    currentKey.current = key;

    for (const timer of restoreTimers.current) window.clearTimeout(timer);
    restoreTimers.current = [];

    if (!isPop.current) return;
    let saved: number | null = null;
    try {
      const raw = window.sessionStorage.getItem(key);
      if (raw != null) {
        const parsed = Number(raw);
        if (Number.isFinite(parsed) && parsed >= 0) saved = parsed;
      }
    } catch {
      // ignore
    }
    if (saved == null) return;
    const target = saved;

    const tryRestore = () => {
      const max = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      window.scrollTo({ top: Math.min(target, max), left: 0, behavior: "instant" as ScrollBehavior });
      return max >= target;
    };

    window.requestAnimationFrame(() => {
      if (tryRestore()) return;
      // Content may still be streaming in: try twice more.
      restoreTimers.current.push(window.setTimeout(tryRestore, 120));
      restoreTimers.current.push(window.setTimeout(tryRestore, 420));
    });

    return () => {
      for (const timer of restoreTimers.current) window.clearTimeout(timer);
      restoreTimers.current = [];
    };
  }, [key]);

  return null;
}
