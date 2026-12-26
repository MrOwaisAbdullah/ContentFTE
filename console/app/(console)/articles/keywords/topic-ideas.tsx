"use client";

/* Ideas from Search Console and web search. Nothing is added until it is ticked. */
import { useState } from "react";
import { useRouter } from "next/navigation";
import { addTopicsAction, topicIdeasAction, topicNumbersAction, webIdeasAction } from "@/actions/manage";
import { outcome, type BulkAnswer } from "@/lib/bulk";
import type { TopicIdeas, WebIdeas } from "@/lib/engine";
import { Alert, BTN_GHOST, BTN_PRIMARY } from "@/lib/ui";

const SEARCH_WHY = { question: "A full question that few click. Answer it on this page.", close: "Close to the top. Improve this page." };

export function TopicIdeasPanel({ site, instance }: { site: string; instance: string }) {
  const router = useRouter();
  const [ideas, setIdeas] = useState<TopicIdeas | null>(null);
  const [web, setWeb] = useState<WebIdeas | null>(null);
  const [subject, setSubject] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [numbers, setNumbers] = useState("");
  const [added, setAdded] = useState<BulkAnswer | null>(null);

  async function run<T extends object>(name: string, ask: () => Promise<T | { error: string }>, take: (answer: T) => void) {
    if (busy) return;
    setBusy(name);
    setError("");
    const res = await ask().catch(() => ({ error: "the engine did not answer" }));
    setBusy("");
    if ("error" in res) setError(res.error);
    else take(res);
  }

  const pick = (query: string, meta: string, href = "") => (
    <li key={query} className="flex flex-wrap items-baseline gap-x-2">
      <label className="touch-h flex cursor-pointer items-center gap-2 text-sm text-ink">
        <input
          type="checkbox"
          checked={picked.includes(query)}
          onChange={(e) => setPicked((p) => (e.target.checked ? [...p, query] : p.filter((q) => q !== query)))}
          className="h-4 w-4 shrink-0 cursor-pointer accent-accent"
        />
        <span className="min-w-0 break-words">{query}</span>
      </label>
      <span className="text-xs text-ink-dim">
        {meta}
        {href ? (
          <a href={href} target="_blank" rel="noreferrer" className="ml-2 text-accent hover:underline">
            where it was asked
          </a>
        ) : null}
      </span>
    </li>
  );

  return (
    <details className="rounded-lg border border-line bg-card p-4">
      <summary className="touch-h cursor-pointer text-sm font-semibold text-ink">Find topic ideas</summary>
      <div className="mt-3 space-y-4">
        <div>
          <button
            type="button"
            disabled={!!busy}
            aria-busy={busy === "console" || undefined}
            onClick={() => run<TopicIdeas>("console", () => topicIdeasAction(instance, site), setIdeas)}
            className={`touch-h ${BTN_GHOST}`}
          >
            {busy === "console" ? "Reading…" : "From Search Console"}
          </button>
          {ideas ? (
            <div className="mt-2 space-y-3" role="status">
              {ideas.why ? <Alert tone="warn">{ideas.why}</Alert> : null}
              {ideas.state === "ready" && !ideas.new.length && !ideas.improve.length ? (
                <p className="text-sm text-ink-dim">Nothing stands out yet. This fills up as the site gets more searches.</p>
              ) : null}
              {ideas.new.length ? (
                <div>
                  <h3 className="text-xs font-semibold text-ink">No page answers these yet</h3>
                  <ul>{ideas.new.map((r) => pick(r.query, `seen ${r.impressions} times`))}</ul>
                </div>
              ) : null}
              {ideas.improve.length ? (
                <div>
                  <h3 className="text-xs font-semibold text-ink">Improve a page you have, don&apos;t write a new one</h3>
                  <ul className="mt-1 space-y-2">
                    {ideas.improve.map((r) => (
                      <li key={r.query} className="break-words text-sm text-ink">
                        {r.query}
                        <span className="block text-xs text-ink-dim">
                          {SEARCH_WHY[r.why]} Position {r.position}, seen {r.impressions} times.{" "}
                          <a href={r.page} target="_blank" rel="noreferrer" className="break-all text-accent hover:underline">
                            {r.page}
                          </a>
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>

        <form
          className="border-t border-line/60 pt-3"
          onSubmit={(e) => {
            e.preventDefault();
            void run<WebIdeas>("web", () => webIdeasAction(instance, site, subject), setWeb);
          }}
        >
          <label htmlFor="idea-subject" className="text-sm text-ink">What do people ask about…</label>
          <div className="mt-1 flex flex-wrap gap-2">
            <input
              id="idea-subject"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              required
              minLength={3}
              maxLength={120}
              placeholder="kitchen bins"
              className="touch-h min-w-0 flex-1 rounded-md border border-line bg-page px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent"
            />
            <button type="submit" disabled={!!busy} aria-busy={busy === "web" || undefined} className={`touch-h ${BTN_GHOST}`}>
              {busy === "web" ? "Searching…" : "Search the web"}
            </button>
          </div>
          {web ? (
            <div className="mt-2" role="status">
              {web.questions.length ? (
                <ul>{web.questions.map((q) => pick(q.query, "", q.url))}</ul>
              ) : (
                <p className="text-sm text-ink-dim">No clear questions came back. These pages did:</p>
              )}
              {!web.questions.length ? (
                <ul className="mt-1 space-y-1 text-xs">
                  {web.pages.map((p) => (
                    <li key={p.url} className="break-words">
                      <a href={p.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">{p.title}</a>
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
        </form>

        <div className="flex flex-wrap items-center gap-2 border-t border-line/60 pt-3">
          <button
            type="button"
            disabled={!!busy}
            aria-busy={busy === "numbers" || undefined}
            onClick={() =>
              run<{ looked_up: number; note?: string }>("numbers", () => topicNumbersAction(instance, site), (res) => {
                setNumbers(res.note && !res.looked_up ? res.note : `Numbers saved for ${res.looked_up} ${res.looked_up === 1 ? "topic" : "topics"}.${res.note ? ` ${res.note}` : ""}`);
                router.refresh();
              })
            }
            className={`touch-h ${BTN_GHOST}`}
          >
            {busy === "numbers" ? "Looking up…" : "Get search numbers (DataForSEO)"}
          </button>
          <span role="status" className="text-xs text-ink-dim">{numbers}</span>
        </div>

        <div role="status" aria-live="polite" className="space-y-2">
          {error ? <Alert tone="error">{error}</Alert> : null}
          {added ? (
            <Alert tone={added.error || added.failed ? "warn" : "success"}>
              {added.error || outcome(added, ["topic", "topics"], "added")}
              {added.results.filter((r) => !r.ok).map((r) => (
                <span key={r.label} className="block break-words text-xs">{r.label}: {r.covered_by ? `already covered by "${r.covered_by}"` : r.problem}</span>
              ))}
            </Alert>
          ) : null}
        </div>
        {picked.length ? (
          <button
            type="button"
            disabled={!!busy}
            className={`touch-h ${BTN_PRIMARY}`}
            onClick={async () => {
              setBusy("add");
              const res = await addTopicsAction(instance, site, picked.join("\n"), false).catch(
                (): BulkAnswer => ({ done: 0, failed: 0, results: [], error: "the engine did not answer" }),
              );
              setBusy("");
              setAdded(res);
              if (!res.error) setPicked([]);
              router.refresh();
            }}
          >
            {busy === "add" ? "Adding…" : `Add ${picked.length} ${picked.length === 1 ? "topic" : "topics"}`}
          </button>
        ) : null}
      </div>
    </details>
  );
}
