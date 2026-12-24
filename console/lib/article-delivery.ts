// What a published article should be called. "Published" only means somebody pressed the button: the post may be
// waiting as a draft in WordPress, or may never have arrived. Pure, so the node test suite can import it.

export type Delivery = "" | "live" | "draft" | "failed";

/** The status to show and count: not_sent / wp_draft in place of "published" when the post is not on the site. */
export function shownStatus(a: { status: string; delivery?: string }): string {
  if (a.status === "published" && a.delivery === "failed") return "not_sent";
  if (a.status === "published" && a.delivery === "draft") return "wp_draft";
  return a.status;
}
