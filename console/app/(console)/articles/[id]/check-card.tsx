/* The one card before approval: what blocks it (with where to fix each point), suggestions, and the decision. */
import Link from "next/link";
import { CircleCheck, TriangleAlert } from "lucide-react";
import { approveArticleAction, decideArticleAction, reviewArticleAction } from "@/actions/articles";
import type { GateItem } from "@/lib/gate-words";
import { BTN_DANGER, BTN_GHOST, BTN_GOLD, SectionCard } from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";
import { EvidenceForm, OpenButton } from "./check-actions";
import { Rewrite } from "./next-action";
import { HandoverNotes, ReviewSummary } from "./review-summary";
import { QuestionsForm } from "./questions-form";
import type { ArticleMaterial } from "@/lib/engine";
import type { Handover, ReviewRaw } from "@/lib/review";

const NOTE =
  "w-full rounded-md border border-line bg-page px-3 py-2 text-base text-ink placeholder:text-ink-faint/70 focus:border-accent sm:text-sm";

function Where({ target, articleId }: { target: GateItem["target"]; articleId: number }) {
  if (target === "content") return <OpenButton what="editor" />;
  if (target === "brief") return <OpenButton what="brief" />;
  if (target === "seo" || target === "media") {
    return (
      <Link href={`/articles/${articleId}?tab=${target}`} className={`${BTN_GHOST} touch-h`}>
        {target === "seo" ? "Open Search preview" : "Open Images"}
      </Link>
    );
  }
  return null;
}

/** The points, then one button per place where they are fixed. `skip`: a place whose form is already on the card. */
function Points({ items, articleId, skip }: { items: GateItem[]; articleId: number; skip?: GateItem["target"] }) {
  const places = [...new Set(items.map((i) => i.target))].filter((p) => p && p !== skip);
  return (
    <div className="space-y-3">
      <ol className="list-decimal space-y-3 pl-5">
        {items.map((item) => (
          <li key={`${item.title}\n${item.fix}`} className="text-sm leading-6">
            <p className="break-words font-medium text-ink">{item.title}</p>
            {item.fix ? <p className="break-words text-ink-dim">{item.fix}</p> : null}
          </li>
        ))}
      </ol>
      {places.length ? (
        <div className="flex flex-wrap gap-2">
          {places.map((p) => (
            <Where key={p} target={p} articleId={articleId} />
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** "No" in two kinds: change this text, or don't want the article at all. Both keep the reason for the writer. */
export function SendBackForm({ articleId }: { articleId: number }) {
  return (
    <div className="space-y-1 border-t border-line/60 pt-3">
      <details>
        <summary className="touch-h cursor-pointer text-sm text-ink-dim">Not ready? Say what should change</summary>
        <form action={decideArticleAction} className="mt-2 space-y-2">
          <input type="hidden" name="id" value={articleId} />
          <input type="hidden" name="decision" value="send_back" />
          <textarea aria-label="What should change" name="reason" required minLength={5} maxLength={600} rows={3} placeholder="For example: add our own prices, and cut the history part" className={NOTE} />
          <PendingButton className={`${BTN_GHOST} touch-h`} pendingLabel="Sending…">
            Send back
          </PendingButton>
        </form>
      </details>
      <details>
        <summary className="touch-h cursor-pointer text-sm text-ink-dim">Don&apos;t want it at all? Reject it</summary>
        <form action={decideArticleAction} className="mt-2 space-y-2">
          <input type="hidden" name="id" value={articleId} />
          <input type="hidden" name="decision" value="reject" />
          <textarea aria-label="Why you don't want it" name="reason" required minLength={5} maxLength={600} rows={2} placeholder="For example: our customers never ask about this" className={NOTE} />
          <label className="touch-h flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" name="keep_topic" value="1" className="h-4 w-4 shrink-0 accent-accent" />
            Keep the topic, so a new article can be written about it
          </label>
          <PendingButton className={`${BTN_DANGER} touch-h`} pendingLabel="Rejecting…">
            Reject it
          </PendingButton>
        </form>
      </details>
    </div>
  );
}

export function CheckCard({
  articleId,
  checked,
  enforced,
  blocking,
  suggestions,
  score,
  selfScored,
  review,
  handover,
  briefText,
  evidence,
  canSendReview,
  questions = [],
}: {
  articleId: number;
  /** False when the engine's check could not be loaded. */
  checked: boolean;
  enforced: boolean;
  blocking: GateItem[];
  suggestions: GateItem[];
  score: number | null;
  /** True when no separate evaluation is saved: the number is then what the writing AI reported about its own text. */
  selfScored: boolean;
  /** What the reviewer found, when somebody reviewed it. */
  review?: ReviewRaw;
  handover?: Handover | null;
  /** The brief to save back with new details (the stored one, or a starter). */
  briefText: string;
  evidence: string;
  canSendReview: boolean;
  /** Set when the failed checks ask the owner something. */
  questions?: ArticleMaterial["questions"];
}) {
  const n = blocking.length;
  const things = n === 1 ? "thing" : "things";
  const mustForce = n > 0 && enforced;
  const reviewed = !!review?.state && review.state !== "none";
  return (
    <SectionCard title="Check before you approve" id="decision">
      <div className="space-y-4">
        {!checked ? (
          <p className="text-sm text-ink">
            The automatic check could not run. Reload the page to try again, or read the article carefully before you
            approve.
          </p>
        ) : n > 0 ? (
          <>
            <p className="flex items-start gap-2 text-sm font-semibold text-ink">
              <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden />
              {enforced ? `${n} ${things} to fix before this can be approved` : `${n} ${things} to check before you approve`}
            </p>
            <Points items={blocking} articleId={articleId} skip="brief" />
            {!reviewed && blocking.some((i) => i.recorded) ? (
              <p className="text-xs leading-5 text-ink-dim">
                The quality score was given when the article was written. Editing by hand does not change it; Rewrite
                scores it again.
              </p>
            ) : null}
          </>
        ) : (
          <p className="flex items-start gap-2 text-sm font-semibold text-ink">
            <CircleCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden />
            Everything passed
          </p>
        )}

        {questions.length ? (
          <div className="rounded-lg border border-line bg-surface/40 p-3">
            <p className="text-sm font-semibold text-ink">Answer these, then press Rewrite</p>
            <QuestionsForm articleId={articleId} questions={questions} />
            {questions.some((q) => q.answer) ? (
              <div className="mt-3 border-t border-line/60 pt-3">
                <Rewrite id={articleId} />
              </div>
            ) : null}
          </div>
        ) : blocking.some((i) => i.target === "brief") ? (
          <div className="space-y-3 rounded-lg border border-line bg-surface/40 p-3">
            <EvidenceForm key={evidence} articleId={articleId} briefText={briefText} evidence={evidence} />
            {evidence ? (
              <div className="space-y-2 border-t border-line/60 pt-3">
                <p className="text-xs leading-5 text-ink-dim">
                  Your details are saved. Rewrite the article so that it uses them.
                </p>
                <Rewrite id={articleId} />
              </div>
            ) : null}
          </div>
        ) : null}

        <ReviewSummary review={review} />
        {review?.state !== "current" ? (
          <form action={reviewArticleAction} className="space-y-1">
            <input type="hidden" name="id" value={articleId} />
            <PendingButton className={`${BTN_GHOST} touch-h`} pendingLabel="Reviewing. This takes a minute or two…">
              {review?.state === "stale" ? "Review it again" : "Review it now"}
            </PendingButton>
            <p className="text-xs text-ink-dim">A second AI reads the text and scores it. It uses AI credits and approves nothing.</p>
          </form>
        ) : null}
        <HandoverNotes handover={handover} />

        {score !== null && !reviewed ? (
          <p className="text-sm text-ink-dim">
            {selfScored ? `Score reported by the AI writer: ${score} out of 100. It is not an independent check.` : `Quality score: ${score} out of 100`}
          </p>
        ) : null}

        {suggestions.length > 0 ? (
          <details className="border-t border-line/60 pt-3">
            <summary className="touch-h cursor-pointer text-sm text-ink-dim">Suggestions ({suggestions.length})</summary>
            <div className="mt-2">
              <Points items={suggestions} articleId={articleId} />
            </div>
          </details>
        ) : null}

        <form action={approveArticleAction} className="space-y-3 border-t border-line/60 pt-3">
          <input type="hidden" name="id" value={articleId} />
          <input type="hidden" name="approved" value="1" />
          {mustForce ? (
            <label className="touch-h flex items-start gap-2 text-sm leading-6 text-ink">
              <input type="checkbox" name="force" value="1" required className="mt-1 h-4 w-4 shrink-0 accent-accent" />
              <span>Approve anyway. I have read the points above; this is recorded.</span>
            </label>
          ) : null}
          <input aria-label="Approval note" name="note" placeholder="Note about your approval (optional)" className={NOTE} />
          <PendingButton className={`${mustForce ? BTN_GHOST : BTN_GOLD} touch-h w-full sm:w-auto sm:px-8`} pendingLabel="Approving…">
            Approve
          </PendingButton>
        </form>
        {canSendReview ? <SendBackForm articleId={articleId} /> : null}
      </div>
    </SectionCard>
  );
}
