"use client";

/* Add one topic or a whole list, one per line. The answer names the ones the site already covers. */
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { addTopicsAction } from "@/actions/manage";
import { outcome, type BulkAnswer } from "@/lib/bulk";
import { Alert, BTN_PRIMARY } from "@/lib/ui";

export function AddTopics({ site, instance }: { site: string; instance: string }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [overlap, setOverlap] = useState(false);
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState<BulkAnswer | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const lines = text.split("\n").filter((l) => l.trim()).length;
  const open = answer?.results.filter((r) => !r.ok) ?? [];
  const known = answer?.results.filter((r) => r.ok && r.note) ?? [];

  return (
    <form
      className="rounded-lg border border-line bg-card p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        if (busy) return;
        if (!lines) return field.current?.focus();
        setBusy(true);
        const res = await addTopicsAction(instance, site, text, overlap).catch(
          (): BulkAnswer => ({ done: 0, failed: 0, results: [], error: "the engine did not answer" }),
        );
        setBusy(false);
        setAnswer(res);
        // What was not added stays in the box, ready to be changed or added anyway.
        if (!res.error) setText(res.results.filter((r) => !r.ok).map((r) => r.label).join("\n"));
        router.refresh();
      }}
    >
      <label htmlFor="new-topics" className="text-sm font-semibold text-ink">Add topics</label>
      <p id="new-topics-help" className="mt-0.5 text-xs text-ink-dim">
        One per line, in the words people would search for. They are approved right away, because you chose them.
      </p>
      <textarea
        id="new-topics"
        ref={field}
        rows={3}
        value={text}
        onChange={(e) => setText(e.target.value)}
        aria-describedby="new-topics-help"
        placeholder={"how big should a kitchen bin be\nbest bin for a small kitchen"}
        className="mt-2 w-full rounded-md border border-line bg-page px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent"
      />
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2">
        <button type="submit" disabled={busy} aria-busy={busy || undefined} className={`touch-h ${BTN_PRIMARY}`}>
          <Plus className="h-3.5 w-3.5" aria-hidden />
          {busy ? "Adding…" : lines > 1 ? `Add ${lines} topics` : "Add topic"}
        </button>
        <label className="touch-h flex cursor-pointer items-center gap-2 text-xs text-ink-dim">
          <input type="checkbox" checked={overlap} onChange={(e) => setOverlap(e.target.checked)} className="h-4 w-4 cursor-pointer accent-accent" />
          Add them even if the site already covers something close
        </label>
      </div>
      <div role="status" aria-live="polite">
        {answer ? (
          <div className="mt-3">
            <Alert tone={answer.error ? "error" : open.length ? "warn" : "success"}>
              <span>{answer.error || answer.done || !open.length ? outcome({ ...answer, failed: 0 }, ["topic", "topics"], "added") : "Nothing was added."}</span>
              {open.length || known.length ? (
                <ul className="mt-1.5 space-y-1 text-xs">
                  {[...open, ...known].map((r, i) => (
                    <li key={i} className="break-words">
                      <span className="font-medium">{r.label}</span>: {r.problem ? plainRefusal(r.problem, r.covered_by) : r.note}
                    </li>
                  ))}
                </ul>
              ) : null}
            </Alert>
          </div>
        ) : null}
      </div>
    </form>
  );
}

function plainRefusal(problem: string, coveredBy?: string): string {
  return coveredBy ? `you already cover this with "${coveredBy}". Improve that one, or tick the box above to add it anyway.` : problem;
}
