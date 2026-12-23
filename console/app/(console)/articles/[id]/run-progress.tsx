"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { getArticleRunAction } from "@/actions/articles";
import type { ArticleRun } from "@/lib/engine";
import { formatElapsed, isRunActive } from "./flow";

const POLL_MS = 4_000;

const SAYING: Record<string, string> = {
  queued: "Waiting to start.",
  writing: "Writing the article.",
  images: "The text is written. Making the pictures.",
};

/** Live progress of a background run. Asks every 4 seconds while the tab is visible, then reloads the page data. */
export function RunProgress({ articleId, initial }: { articleId: number; initial: ArticleRun }) {
  const router = useRouter();
  const [run, setRun] = useState(initial);
  const [now, setNow] = useState<number | null>(null);
  const [lost, setLost] = useState(false);

  useEffect(() => {
    let timer: number | undefined;
    let asking = false;
    let over = false;

    const stop = () => {
      window.clearInterval(timer);
      timer = undefined;
    };
    const ask = async () => {
      if (asking || over) return;
      asking = true;
      const view = await getArticleRunAction(articleId).catch(() => null);
      asking = false;
      if (over) return;
      setLost(!view);
      if (!view) return;
      if (view.run) setRun(view.run);
      if (!isRunActive(view.run)) {
        over = true;
        stop();
        router.refresh();
      }
    };
    const start = () => {
      if (timer === undefined && !over && !document.hidden) timer = window.setInterval(ask, POLL_MS);
    };
    const onVisibility = () => {
      if (document.hidden) stop();
      else {
        void ask();
        start();
      }
    };

    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      over = true;
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [articleId, router]);

  // The clock starts after mount so the server and browser render the same first HTML.
  useEffect(() => {
    setNow(Date.now());
    const tick = window.setInterval(() => setNow(Date.now()), 1_000);
    return () => window.clearInterval(tick);
  }, []);

  const started = Date.parse(run.started_at || "");

  return (
    <div className="space-y-2">
      <p className="flex items-center gap-2 text-sm text-ink" aria-live="polite">
        <Loader2 className="h-4 w-4 shrink-0 animate-spin text-accent" aria-hidden />
        {SAYING[run.state] || "Finishing up."}
      </p>
      {now !== null && Number.isFinite(started) ? (
        <p className="font-mono text-xs text-ink-dim">Time so far: {formatElapsed(now - started)}</p>
      ) : null}
      <p className="text-xs leading-5 text-ink-dim">
        This usually takes a few minutes. You can leave this page; the work carries on and is saved here.
      </p>
      {lost ? <p className="text-xs text-ink-dim">Could not check the progress just now. Trying again.</p> : null}
    </div>
  );
}
