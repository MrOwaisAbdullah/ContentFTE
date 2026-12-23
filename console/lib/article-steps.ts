// The three planning steps, in order. Each is its own step with its own list and its own run button.
export type PlanKey = "keywords" | "research" | "briefs";

export const PLAN_STEPS: { key: PlanKey; label: string; href: string }[] = [
  { key: "keywords", label: "Keywords", href: "/articles/keywords" },
  { key: "research", label: "Research", href: "/articles/research" },
  { key: "briefs", label: "Briefs", href: "/articles/briefs" },
];

/** Where a hand-started step may return to. An allow-list, so a form cannot send people elsewhere. */
const RUN_RETURN: Record<string, string> = {
  research: "/articles/research",
  briefs: "/articles/briefs",
};

const RUN_NAMES: Record<string, string> = {
  research: "Research has started. The findings appear on this page in a few minutes.",
  brief: "The brief is being written. It appears on this page in a few minutes.",
  content: "Writing has started. The draft appears in Articles, then in Review.",
};

export function stageLanding(stage: string, from: string, site: string, error?: string): string {
  const base = RUN_RETURN[from] ?? "/logs";
  const qs = new URLSearchParams();
  if (site) qs.set("site", site);
  if (base === "/logs") qs.set("kind", "stage");
  qs.set(error ? "err" : "ok", error ?? RUN_NAMES[stage] ?? "The run has started. Its result appears in the list when it finishes.");
  return `${base}?${qs}`;
}
