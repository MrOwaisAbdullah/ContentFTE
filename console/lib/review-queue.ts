// Which article statuses mean "a finished draft waiting for a person's decision".
// The engine gives a newly written article `drafted`, so it must count as waiting
// for review. Only `generating` means "still being written".
// Pure module (no React, no engine imports) so tests can import it directly.

export const REVIEW_STATUSES = ["generated", "needs_review", "drafted"] as const;
export type ReviewStatus = (typeof REVIEW_STATUSES)[number];

/** Lower rank shows first. Flagged drafts come before new ones; drafted and generated share a rank. */
export const REVIEW_RANK: Record<ReviewStatus, number> = {
  needs_review: 0,
  generated: 1,
  drafted: 1,
};

export function isReviewStatus(status: string): status is ReviewStatus {
  return (REVIEW_STATUSES as readonly string[]).includes(status);
}

/** Number of drafts waiting for review, from an ArticleStats.by_status map. */
export function reviewWaitingCount(byStatus: Record<string, number | undefined>): number {
  return REVIEW_STATUSES.reduce((sum, status) => sum + (byStatus[status] ?? 0), 0);
}

/** Keeps only drafts waiting for review and sorts them: flagged first, then oldest first. */
export function sortReviewQueue<T extends { status: string; created_at?: string | null }>(
  articles: readonly T[],
): T[] {
  const rank = (status: string) => REVIEW_RANK[status as ReviewStatus] ?? 9;
  return articles
    .filter((a) => isReviewStatus(a.status))
    .sort(
      (a, b) =>
        rank(a.status) - rank(b.status) || (a.created_at || "").localeCompare(b.created_at || ""),
    );
}
