"use client";

import { useActionState, useState } from "react";
import { updateBriefAction } from "@/actions/articles";
import { Alert, BTN_PRIMARY, SectionCard } from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";

const FIELD =
  "w-full rounded-md border border-line bg-page px-3 py-2 text-base leading-6 text-ink focus:border-accent sm:text-sm";

/** The saved brief and, when nothing is being written, a form to replace it. */
export function BriefSection({
  articleId,
  text,
  evidence,
  starter,
  editable,
  hasContent,
}: {
  articleId: number;
  text: string;
  evidence: string;
  /** Prefill for articles that have no pasted brief. */
  starter: string;
  editable: boolean;
  hasContent: boolean;
}) {
  const [state, formAction] = useActionState(updateBriefAction, { error: "", attempt: 0 });
  const [brief, setBrief] = useState(text || starter);
  const [details, setDetails] = useState(evidence);

  return (
    <SectionCard title="Brief" id="brief">
      {text ? (
        <p className="max-h-60 overflow-auto whitespace-pre-wrap break-words text-sm leading-6 text-ink-dim" tabIndex={0}>
          {text}
        </p>
      ) : (
        <p className="text-sm text-ink-dim">No brief was saved for this article.</p>
      )}
      {evidence ? (
        <div className="mt-3 border-t border-line/60 pt-3">
          <h3 className="text-xs font-medium text-ink">Real details from your business</h3>
          <p className="mt-1 whitespace-pre-wrap break-words text-sm leading-6 text-ink-dim">{evidence}</p>
        </div>
      ) : null}

      {editable ? (
        <details id="edit-brief" className="mt-3 border-t border-line/60 pt-3" open={state.error ? true : undefined}>
          <summary className="touch-h cursor-pointer text-sm font-medium text-accent">Edit brief</summary>
          <form action={formAction} className="mt-3 space-y-3">
            <input type="hidden" name="id" value={articleId} />
            {state.error ? (
              <div role="alert">
                <Alert tone="error">{state.error}</Alert>
              </div>
            ) : null}
            <div className="space-y-1">
              <label htmlFor="brief-text" className="block text-xs font-medium text-ink">
                Brief
              </label>
              <textarea
                id="brief-text"
                name="text"
                rows={10}
                maxLength={12000}
                value={brief}
                onChange={(e) => setBrief(e.target.value)}
                className={FIELD}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="brief-evidence" className="block text-xs font-medium text-ink">
                Real details from your business (optional)
              </label>
              <textarea
                id="brief-evidence"
                name="owner_evidence"
                rows={4}
                maxLength={4000}
                value={details}
                onChange={(e) => setDetails(e.target.value)}
                className={FIELD}
              />
            </div>
            {hasContent ? (
              <p className="text-xs text-ink-dim">
                Saving does not change the text you already have. Use Rewrite to write it again from the new brief.
              </p>
            ) : null}
            <PendingButton className={`${BTN_PRIMARY} touch-h`} pendingLabel="Saving…">
              Save brief
            </PendingButton>
          </form>
        </details>
      ) : null}
    </SectionCard>
  );
}
