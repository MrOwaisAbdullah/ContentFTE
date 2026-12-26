// What the owner can decide about articles, for the Articles and Review lists (components/bulk-bar.tsx runs them).
import { Check, CornerUpLeft, RotateCcw, Trash2, XCircle } from "lucide-react";
import { decideArticlesAction, deleteArticlesAction } from "@/actions/manage";
import type { BulkAction, BulkRow } from "@/components/bulk-bar";
import { isReviewStatus } from "@/lib/review-queue";

export interface ArticleRow extends BulkRow {
  status: string;
}

export const ARTICLE_NOUN = ["article", "articles"] as const;

export function articleActions(instance: string, canDelete: boolean): Record<"approve" | "sendBack" | "reject" | "reopen" | "remove", BulkAction<ArticleRow>> {
  const one = (rows: ArticleRow[]) => rows.length === 1;
  return {
    approve: {
      key: "approve",
      label: "Approve",
      icon: Check,
      tone: "primary",
      done: "approved",
      size: 5, // each one goes through every quality check, links included
      can: (r) => isReviewStatus(r.status),
      ask: (rows) =>
        one(rows)
          ? null
          : {
              title: `Approve ${rows.length} articles without opening them?`,
              text: "Each one goes through the quality checks first. One that does not pass stays here with the reason. A site on Autopilot publishes approved articles on its schedule.",
              button: `Approve ${rows.length}`,
            },
      run: (ids) => decideArticlesAction(instance, ids, "approve"),
    },
    sendBack: {
      key: "send_back",
      label: "Send back",
      icon: CornerUpLeft,
      done: "sent back",
      can: (r) => isReviewStatus(r.status) || r.status === "approved",
      ask: (rows) => ({
        title: one(rows) ? `Send "${rows[0].label}" back?` : `Send ${rows.length} articles back?`,
        text: "The article stays in Review as Needs changes. Press Rewrite on its page and the writer changes what you say here.",
        button: "Send back",
      }),
      reason: { label: "What should change?", placeholder: "For example: add our own prices, and cut the history part" },
      run: (ids, { reason }) => decideArticlesAction(instance, ids, "send_back", reason),
    },
    reject: {
      key: "reject",
      label: "Reject",
      icon: XCircle,
      tone: "danger",
      done: "rejected",
      can: (r) => r.status !== "published" && r.status !== "rejected",
      ask: (rows) => ({
        title: one(rows) ? `Reject "${rows[0].label}"?` : `Reject ${rows.length} articles?`,
        text: "Use this when you do not want the article at all. It moves to Rejected and you can bring it back. Your reason is shown to the writer the next time.",
        button: one(rows) ? "Reject it" : `Reject ${rows.length}`,
      }),
      reason: { label: "Why don't you want it?", placeholder: "For example: our customers never ask about this" },
      option: "Keep the topic, so a new article can be written about it",
      run: (ids, { reason, option }) => decideArticlesAction(instance, ids, "reject", reason, option),
    },
    reopen: {
      key: "reopen",
      label: "Bring back",
      icon: RotateCcw,
      done: "brought back",
      can: (r) => r.status === "rejected",
      ask: () => null,
      run: (ids) => decideArticlesAction(instance, ids, "reopen"),
    },
    remove: {
      key: "delete",
      label: "Delete",
      icon: Trash2,
      tone: "danger",
      done: "deleted",
      can: (r) => canDelete && r.status !== "published",
      ask: (rows) => ({
        title: one(rows) ? `Delete "${rows[0].label}"?` : `Delete ${rows.length} articles?`,
        text: "The text is gone for good. What it cost still counts for this month. Published articles are never deleted here.",
        button: one(rows) ? "Delete it" : `Delete ${rows.length}`,
      }),
      run: (ids) => deleteArticlesAction(instance, ids),
    },
  };
}
