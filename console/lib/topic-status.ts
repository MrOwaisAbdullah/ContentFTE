// Where a topic stands, in the owner's words, and what can still be done with it. Pure, so node tests can import it.

export const TOPIC_STATUS: Record<string, string> = {
  researched: "Waiting for you",
  approved: "Approved",
  queued: "Next in line",
  briefed: "Brief ready",
  drafted: "Article written",
  published: "Published",
  ranking: "On Google",
  won: "Doing well",
  lost: "Not ranking",
  retired: "Rejected",
};

/** The order of the filter buttons: what needs the owner first. */
export const TOPIC_ORDER = ["researched", "approved", "queued", "briefed", "drafted", "published", "ranking", "won", "lost", "retired"];

export function topicStatus(status: string): string {
  return TOPIC_STATUS[status] ?? (status ? status.charAt(0).toUpperCase() + status.slice(1).replace(/_/g, " ") : "");
}

/** Nothing has been written for it yet, so the decision can still change. */
export function isOpenTopic(status: string): boolean {
  return status === "researched" || status === "approved" || status === "queued";
}

export const SCORE_PARTS: Record<string, string> = {
  demand: "People search for it",
  win: "You can rank for it",
  fit: "It fits your business",
  first_hand: "You have something of your own to say",
  coverage: "You have not covered it yet",
};
