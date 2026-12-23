"use client";

/* The interactive parts of the "Check before you approve" card. */
import { useActionState, useState } from "react";
import { updateBriefAction } from "@/actions/articles";
import { Alert, BTN_GHOST, BTN_PRIMARY } from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";

/** Opens the article editor or the Edit brief form further down the same page and moves to it. */
export function OpenButton({ what }: { what: "editor" | "brief" }) {
  return (
    <button
      type="button"
      className={`${BTN_GHOST} touch-h`}
      onClick={() => {
        let el: HTMLElement | null;
        if (what === "editor") {
          el = document.getElementById("editor");
          el?.querySelector<HTMLButtonElement>('[role="tab"]:nth-of-type(2)')?.click();
          el?.querySelector<HTMLElement>('[role="tab"]:nth-of-type(2)')?.focus({ preventScroll: true });
        } else {
          el = document.getElementById("edit-brief");
          el?.setAttribute("open", "");
          el?.querySelector<HTMLElement>("summary")?.focus({ preventScroll: true });
        }
        el?.scrollIntoView({ block: "start" });
      }}
    >
      {what === "editor" ? "Edit the text" : "Open the brief"}
    </button>
  );
}

/** Adds a real business detail to the saved brief without leaving the card. */
export function EvidenceForm({ articleId, briefText, evidence }: { articleId: number; briefText: string; evidence: string }) {
  const [state, formAction] = useActionState(updateBriefAction, { error: "", attempt: 0 });
  const [details, setDetails] = useState(evidence);
  return (
    <form action={formAction} className="space-y-2">
      <input type="hidden" name="id" value={articleId} />
      <textarea aria-label="Saved brief" name="text" value={briefText} readOnly hidden />
      {state.error ? (
        <div role="alert">
          <Alert tone="error">{state.error}</Alert>
        </div>
      ) : null}
      <label htmlFor="check-evidence" className="block text-sm font-medium text-ink">
        Real details from your business
      </label>
      <p id="check-evidence-help" className="text-xs leading-5 text-ink-dim">
        A price, a customer situation, or how you do the work. At least one full sentence. Only write what is true.
      </p>
      <textarea
        id="check-evidence"
        name="owner_evidence"
        rows={3}
        required
        minLength={20}
        maxLength={4000}
        value={details}
        onChange={(e) => setDetails(e.target.value)}
        aria-describedby="check-evidence-help"
        className="w-full rounded-md border border-line bg-page px-3 py-2 text-base leading-6 text-ink focus:border-accent sm:text-sm"
      />
      <PendingButton className={`${BTN_PRIMARY} touch-h`} pendingLabel="Saving…">
        Save details
      </PendingButton>
    </form>
  );
}
