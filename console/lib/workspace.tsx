"use client";

// Article-detail Content tab workspace (docs/console-dashboard-plan.md §5,
// Wave 2): rendered-markdown preview ⟷ raw textarea edit. Markdown renders
// through react-markdown — no raw HTML, never dangerouslySetInnerHTML — and
// is styled by the .prose-console block in globals.css. Saves post through
// the existing patchContentAction, so the edit-log / audit behavior is
// untouched. The mock's ⟨⟷⟩ toggle lives in the card header.

import { useState } from "react";
import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Eye, PencilLine } from "lucide-react";
import { patchContentAction } from "@/actions/articles";
import { BTN_GHOST, BTN_PRIMARY, SectionCard } from "./ui";
import { PendingButton } from "./interactive";

export function ContentWorkspace({
  articleId,
  markdown,
  editCount,
  decideHref,
}: {
  articleId: number;
  markdown: string;
  editCount: number;
  /** Where the reader approves the article; shown after the last line while it waits for a decision. */
  decideHref?: string;
}) {
  // A briefed article has nothing to preview — open in edit (the header
  // Generate button fills it), anything with content opens rendered.
  const [mode, setMode] = useState<"preview" | "edit">(markdown ? "preview" : "edit");

  const seg = (active: boolean) =>
    `flex items-center gap-1.5 rounded px-2.5 py-1 transition-colors ${
      active ? "bg-surface font-medium text-ink" : "text-ink-faint hover:text-ink-dim"
    }`;

  return (
    <SectionCard
      title="Content"
      right={
        <div role="tablist" aria-label="Content mode" className="flex items-center gap-0.5 rounded-md border border-line bg-page p-0.5 text-xs">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "preview"}
            onClick={() => setMode("preview")}
            className={seg(mode === "preview")}
          >
            <Eye className="h-3.5 w-3.5" aria-hidden />
            Preview
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "edit"}
            onClick={() => setMode("edit")}
            className={seg(mode === "edit")}
          >
            <PencilLine className="h-3.5 w-3.5" aria-hidden />
            Edit
          </button>
        </div>
      }
    >
      {mode === "preview" ? (
        markdown ? (
          <>
            {/* The whole text, not a scroll box: people approve what they read here. */}
            <article className="prose-console">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{markdown}</ReactMarkdown>
            </article>
            {decideHref ? (
              <p className="mt-4 flex flex-wrap items-center gap-3 border-t border-line/60 pt-4 text-sm text-ink-dim">
                You have reached the end.
                <Link href={decideHref} className={`${BTN_GHOST} touch-h`}>
                  Go to your decision
                </Link>
              </p>
            ) : null}
          </>
        ) : (
          <p className="py-6 text-center text-sm text-ink-faint">
            No text yet. Press Write this article above, or switch to
            Edit and write the first version.
          </p>
        )
      ) : (
        <form action={patchContentAction} className="space-y-3">
          <input type="hidden" name="id" value={articleId} />
          <textarea aria-label="Article markdown"
            name="content_md"
            defaultValue={markdown}
            rows={24}
            placeholder="The article text. It is empty until the article is written."
            className="w-full rounded-lg border border-line bg-page px-3 py-2 font-mono text-xs leading-5 text-ink-dim outline-none focus:border-accent"
          />
          <div className="flex flex-wrap items-center gap-3">
            <input aria-label="Edit note"
              name="note"
              placeholder="Edit note (optional)"
              className="rounded-md border border-line bg-page px-3 py-1.5 text-xs text-ink placeholder:text-ink-faint/70 focus:border-accent"
            />
            <PendingButton className={BTN_PRIMARY} pendingLabel="Saving…">
              Save text
            </PendingButton>
            <button type="button" onClick={() => setMode("preview")} className={BTN_GHOST}>
              Back to preview
            </button>
          </div>
          <p className="text-[11px] text-ink-faint">
            Every save is kept in History. If the article was approved, it needs approving again.
          </p>
        </form>
      )}
      {editCount > 0 ? (
        <p className="mt-3 border-t border-line/60 pt-3 text-[11px] text-ink-faint">
          {editCount} edit{editCount === 1 ? "" : "s"} saved. The quality score changes only when you rewrite.
        </p>
      ) : null}
    </SectionCard>
  );
}
