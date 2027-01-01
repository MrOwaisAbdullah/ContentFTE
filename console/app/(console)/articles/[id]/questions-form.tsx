/* The owner's answers: on the check card when a check asks for them, otherwise under "Your experience". */
import { saveAnswersAction } from "@/actions/articles";
import type { ArticleMaterial } from "@/lib/engine";
import { PendingButton } from "@/lib/interactive";
import { BTN_PRIMARY } from "@/lib/ui";

export const FIELD = "mt-1 w-full rounded-md border border-line bg-page px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent";

export function QuestionsForm({ articleId, questions }: { articleId: number; questions: ArticleMaterial["questions"] }) {
  return (
    <form action={saveAnswersAction} className="mt-3 space-y-3">
      <input type="hidden" name="id" value={articleId} />
      {questions.map((q, i) => (
        <label key={q.question} className="block break-words text-sm text-ink">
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
  );
}
