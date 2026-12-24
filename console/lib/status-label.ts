// Plain-English names for article (and keyword) statuses. Pure, no React, so the
// node test suite can import it. Colours stay keyed on the raw status in lib/ui.tsx.

const STATUS_LABELS: Record<string, string> = {
  briefed: "Not written yet",
  generating: "Being written",
  drafted: "Ready to review",
  generated: "Ready to review",
  needs_review: "Needs changes",
  approved: "Approved",
  published: "Published",
  wp_draft: "Draft in WordPress",
  not_sent: "Not sent",
  rejected: "Rejected",
};

export function statusLabel(status: string): string {
  const raw = String(status ?? "");
  const known = STATUS_LABELS[raw];
  if (known) return known;
  const plain = raw.replace(/_/g, " ").trim();
  return plain ? plain.charAt(0).toUpperCase() + plain.slice(1) : "";
}
