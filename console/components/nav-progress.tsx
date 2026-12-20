"use client";

// Instant click feedback (plan F.21): a thin top progress bar that starts on
// click (not on arrival), plus shared pending state for the page area and
// programmatic `router.push` calls (`startNavProgress`).
//
// Next's <Link> handles its own click after our capture listener runs, so the
// bar appears immediately. The pending state clears when the URL (pathname or
// search params) changes, on browser Back/Forward, or after a safety timeout.

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { usePathname, useSearchParams } from "next/navigation";

const NAV_START_EVENT = "console:nav-start";
const PENDING_SAFETY_MS = 15_000;

type NavStartDetail = { kind?: string };

export type NavMeasure = {
  kind: string;
  to: string;
  ms: number;
  reason: string;
};

const NavPendingContext = createContext(false);

/** Start the top progress bar for code-driven navigation (`router.push` / `refresh`). */
export function startNavProgress(kind = "programmatic") {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent<NavStartDetail>(NAV_START_EVENT, { detail: { kind } }));
}

export function useNavPending(): boolean {
  return useContext(NavPendingContext);
}

function isInternalNavClick(event: MouseEvent): boolean {
  if (event.defaultPrevented || event.button !== 0) return false;
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return false;
  const target = event.target instanceof Element ? event.target : null;
  const anchor = target?.closest("a[href]") as HTMLAnchorElement | null;
  if (!anchor) return false;
  if (anchor.target && anchor.target !== "_self") return false;
  if (anchor.hasAttribute("download")) return false;
  const href = anchor.getAttribute("href") || "";
  if (!href || href.startsWith("#")) return false;
  let url: URL;
  try {
    url = new URL(anchor.href, window.location.href);
  } catch {
    return false;
  }
  if (url.origin !== window.location.origin) return false;
  if (url.protocol !== "http:" && url.protocol !== "https:") return false;
  const current = window.location;
  // In-page hash jumps are not navigations.
  if (url.pathname === current.pathname && url.search === current.search && url.hash) return false;
  if (url.href === current.href) return false;
  return true;
}

export function NavFeedbackProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState(false);
  const pendingRef = useRef(false);
  const startedAt = useRef<number | null>(null);
  const kindRef = useRef("link");
  const safetyRef = useRef<number | null>(null);
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const search = searchParams.toString();

  const clearSafety = useCallback(() => {
    if (safetyRef.current != null) {
      window.clearTimeout(safetyRef.current);
      safetyRef.current = null;
    }
  }, []);

  const finish = useCallback(
    (reason: string) => {
      clearSafety();
      if (!pendingRef.current) return;
      pendingRef.current = false;
      setPending(false);
      const started = startedAt.current;
      startedAt.current = null;
      if (started == null || typeof performance === "undefined") return;
      try {
        const ms = Math.round(performance.now() - started);
        // Last navigation timing, handy for the before/after measurements in plan F.29.
        (window as unknown as { __consoleLastNav?: NavMeasure }).__consoleLastNav = {
          kind: kindRef.current,
          to: `${window.location.pathname}${window.location.search}`,
          ms,
          reason,
        };
        performance.measure("console-navigation", {
          start: Math.max(0, started),
          duration: ms,
        });
      } catch {
        // performance.measure is best-effort only
      }
    },
    [clearSafety],
  );

  const begin = useCallback(
    (kind: string) => {
      kindRef.current = kind;
      if (!pendingRef.current) {
        pendingRef.current = true;
        startedAt.current =
          typeof performance !== "undefined" ? performance.now() : Date.now();
        setPending(true);
      }
      clearSafety();
      safetyRef.current = window.setTimeout(() => finish("safety-timeout"), PENDING_SAFETY_MS);
    },
    [clearSafety, finish],
  );

  useEffect(() => {
    const onStart = (event: Event) => {
      const detail = (event as CustomEvent<NavStartDetail>).detail;
      begin(detail?.kind || "programmatic");
    };
    const onClick = (event: MouseEvent) => {
      if (isInternalNavClick(event)) begin("link");
    };
    const onPop = () => finish("popstate");
    window.addEventListener(NAV_START_EVENT, onStart);
    document.addEventListener("click", onClick, true);
    window.addEventListener("popstate", onPop);
    return () => {
      window.removeEventListener(NAV_START_EVENT, onStart);
      document.removeEventListener("click", onClick, true);
      window.removeEventListener("popstate", onPop);
      clearSafety();
    };
  }, [begin, finish, clearSafety]);

  // A pathname/search change means the next view has rendered: stop the bar.
  const firstRender = useRef(true);
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    finish("route-change");
  }, [pathname, search, finish]);

  return (
    <NavPendingContext.Provider value={pending}>
      {pending ? (
        <div
          aria-hidden="true"
          data-testid="nav-progress"
          className="pointer-events-none fixed inset-x-0 top-0 z-[80] h-0.5 overflow-hidden bg-accent/20"
        >
          <span className="nav-progress-bar block h-full bg-accent" />
        </div>
      ) : null}
      {children}
    </NavPendingContext.Provider>
  );
}
