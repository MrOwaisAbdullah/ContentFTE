"use client";

import { useEffect, useReducer } from "react";

const FAST_MS = 300;
const SLOW_MS = 1000;
/** Longer than the slowest action (making all the pictures of an article). */
const WATCH_MS = 180_000;

/**
 * Keeps page updates from getting stuck. The React build inside Next 15.5 can lose the signal that a finished update
 * is ready (vercel/next.js#98303): the server has saved and answered, but the old page stays on screen until
 * something else changes. Any state change makes React look again, so this one changes for a while after each click,
 * submit, Enter, or Back/Forward. Remove it once Next is on a version where that is fixed, and re-check approving
 * an article on a production build.
 */
export function PageWaker() {
  const [, wake] = useReducer((n: number) => n + 1, 0);
  useEffect(() => {
    let timer: number | undefined;
    let started = 0;
    const tick = () => {
      wake();
      const age = Date.now() - started;
      timer = age < WATCH_MS ? window.setTimeout(tick, age < 10_000 ? FAST_MS : SLOW_MS) : undefined;
    };
    const start = (event: Event) => {
      if (event instanceof KeyboardEvent && event.key !== "Enter") return;
      started = Date.now();
      window.clearTimeout(timer);
      timer = window.setTimeout(tick, FAST_MS);
    };
    const events = ["click", "submit", "keydown", "popstate"];
    for (const name of events) window.addEventListener(name, start, true);
    return () => {
      window.clearTimeout(timer);
      for (const name of events) window.removeEventListener(name, start, true);
    };
  }, []);
  return null;
}
