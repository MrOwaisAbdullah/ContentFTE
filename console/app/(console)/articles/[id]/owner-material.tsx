/* What only the owner can give the article: three short answers, and a video transcript. */
import { addSourceAction, removeSourceAction, saveAnswersAction } from "@/actions/articles";
import type { ArticleMaterial } from "@/lib/engine";
import { PendingButton } from "@/lib/interactive";
import { BTN_GHOST, BTN_PRIMARY, SectionCard } from "@/lib/ui";

const FIELD = "mt-1 w-full rounded-md border border-line bg-page px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent";
const SUMMARY = "touch-h cursor-pointer text-sm text-ink";
const WHOSE: Record<string, string> = { own: "Your own words", third_party: "Someone else's" };

export function OwnerMaterial({ articleId, material, open }: { articleId: number; material: ArticleMaterial; open: boolean }) {
  const answered = material.questions.filter((q) => q.answer).length;
  return (
    <SectionCard title="Your experience" id="experience">
      <p className="text-sm text-ink-dim">
        This is what no other page has. It is used the next time the article is written, and your answers are remembered for later posts.
      </p>
      <details open={open} className="mt-2">
        <summary className={SUMMARY}>
          Three quick questions ({answered} of {material.questions.length} answered)
        </summary>
        <form action={saveAnswersAction} className="mt-3 space-y-3">
          <input type="hidden" name="id" value={articleId} />
          {material.questions.map((q, i) => (
            <label key={q.question} className="block text-sm text-ink">
              {q.question}
              <input type="hidden" name={`question${i}`} value={q.question} />
              <textarea name={`answer${i}`} rows={2} maxLength={4000} defaultValue={q.answer} className={FIELD} />
            </label>
          ))}
          <p className="text-xs text-ink-dim">Skip any you can&apos;t answer. Only write what is true: the article may say &quot;I&quot; because of it.</p>
          <PendingButton className={`touch-h ${BTN_PRIMARY}`} pendingLabel="Saving…">
            Save answers
          </PendingButton>
        </form>
      </details>
      <details className="mt-2 border-t border-line/60 pt-2">
        <summary className={SUMMARY}>Video transcript{material.sources.length ? ` and other material (${material.sources.length})` : ""}</summary>
        {material.sources.length ? (
          <ul className="mt-2 space-y-2">
            {material.sources.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 text-sm text-ink">
                <span className="min-w-0 break-words">
                  {s.title || s.url || "Transcript"}
                  <span className="block text-xs text-ink-dim">
                    {WHOSE[s.owner] ?? "Someone else's"}, {s.words} words
                  </span>
                </span>
                <form action={removeSourceAction}>
                  <input type="hidden" name="id" value={articleId} />
                  <input type="hidden" name="source" value={s.id} />
                  <PendingButton
                    className={`touch-h ${BTN_GHOST}`}
                    pendingLabel="Removing…"
                    aria-label={`Remove ${s.title || s.url || "transcript"}`}
                    confirmMessage="Remove this material from the article?"
                    confirmButtonLabel="Remove"
                  >
                    Remove
                  </PendingButton>
                </form>
              </li>
            ))}
          </ul>
        ) : null}
        <form action={addSourceAction} className="mt-3 space-y-3">
          <input type="hidden" name="id" value={articleId} />
          <fieldset className="text-sm text-ink">
            <legend>Whose video is it?</legend>
            <label className="touch-h mt-1 flex items-center gap-2">
              <input type="radio" name="owner" value="own" required className="h-4 w-4 accent-accent" />
              Mine: it counts as my own experience
            </label>
            <label className="touch-h flex items-center gap-2">
              <input type="radio" name="owner" value="third_party" required className="h-4 w-4 accent-accent" />
              Someone else&apos;s: ideas and short linked quotes only
            </label>
          </fieldset>
          <label className="block text-sm text-ink">
            Address of the video (needed for someone else&apos;s)
            <input name="url" type="url" maxLength={500} placeholder="https://www.youtube.com/watch?v=…" className={FIELD} />
          </label>
          <label className="block text-sm text-ink">
            Transcript
            <textarea name="text" required minLength={40} maxLength={120000} rows={5} placeholder="On YouTube: open the description, press Show transcript, copy it and paste it here." className={FIELD} />
          </label>
          <PendingButton className={`touch-h ${BTN_GHOST}`} pendingLabel="Saving…">
            Add transcript
          </PendingButton>
        </form>
      </details>
    </SectionCard>
  );
}
