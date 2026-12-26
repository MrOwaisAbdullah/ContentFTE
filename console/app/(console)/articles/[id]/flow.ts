/* Pure: what the article page shows at the top. Maps article status + background run to the step tracker and the one
   next action. No React, so it is unit-tested (tests/article-flow.test.ts). */
import type { ArticleRun } from "@/lib/engine";
import { sortReviewQueue } from "@/lib/review-queue";

export type Phase = "briefed" | "running" | "failed" | "review" | "rejected" | "approved" | "published";
export type StepState = "done" | "current" | "failed" | "todo" | "skipped";
export type StepKey = "brief" | "writing" | "images" | "review" | "publish";
export type Step = { key: StepKey; label: string; state: StepState };

const LABELS: [StepKey, string][] = [
  ["brief", "Brief"],
  ["writing", "Writing"],
  ["images", "Images"],
  ["review", "Review"],
  ["publish", "Publish"],
];

export function isRunActive(run: ArticleRun | null | undefined): boolean {
  return run?.state === "queued" || run?.state === "writing" || run?.state === "images";
}

export function articleFlow({
  status,
  hasContent,
  hasImages = false,
  publishFailed = false,
  wpDraft = false,
  run,
}: {
  status: string;
  hasContent: boolean;
  hasImages?: boolean;
  /** Marked published, but the site refused the post. */
  publishFailed?: boolean;
  /** Sent to WordPress as a draft that nobody has published there yet. */
  wpDraft?: boolean;
  run: ArticleRun | null;
}): { phase: Phase; steps: Step[] } {
  let phase: Phase;
  if (isRunActive(run)) phase = "running";
  else if (status === "published") phase = "published";
  else if (status === "rejected") phase = "rejected";
  // An approved draft is still good if a later rewrite failed; the page mentions that beside Publish.
  else if (status === "approved" && hasContent) phase = "approved";
  else if (run?.state === "failed") phase = "failed";
  else phase = hasContent ? "review" : "briefed";

  const images: StepState = hasImages ? "done" : "skipped";
  const states: Record<Phase, StepState[]> = {
    briefed: ["done", "current", "todo", "todo", "todo"],
    running:
      run?.state === "images"
        ? ["done", "done", "current", "todo", "todo"]
        : ["done", "current", "todo", "todo", "todo"],
    failed: ["done", "failed", "todo", "todo", "todo"],
    review: ["done", "done", images, "current", "todo"],
    rejected: ["done", hasContent ? "done" : "skipped", images, "done", "skipped"],
    approved: ["done", "done", images, "done", "current"],
    published: ["done", "done", images, "done", publishFailed ? "failed" : wpDraft ? "current" : "done"],
  };
  return { phase, steps: LABELS.map(([key, label], i) => ({ key, label, state: states[phase][i] })) };
}

export function isAiKeyProblem(code: string | undefined): boolean {
  return code === "ai_not_configured" || code === "ai_key_rejected" || code === "ai_quota";
}

const JARGON = /generate_content|contentfte_|_API_KEY|regenerate=true|meta\./;
const RAW = /^(generation failed|agent returned|generated content|[A-Za-z]+(Error|Exception):)/;

/** The saved failure in words a site owner can act on; `detail` keeps the raw text when we replaced it. */
export function plainFailure(run: ArticleRun): {
  message: string;
  next: string;
  detail: string;
  existingId: number | null;
} {
  const error = run.error || "";
  const next = run.next || "";
  if (run.code === "existing_page") {
    const m = /^article (\d+) /.exec(error);
    return {
      message: "A published article on your site already covers this topic.",
      next: "Open that article and rewrite it, or change the topic in the brief below.",
      detail: error,
      existingId: m ? Number(m[1]) : null,
    };
  }
  const raw = !error || RAW.test(error);
  return {
    message: raw ? "Something went wrong while writing this article." : error,
    next: !next || JARGON.test(next) ? "Try again. If it fails again, check the brief and the AI key." : next,
    detail: raw ? error : "",
    existingId: null,
  };
}

export function formatElapsed(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  const m = Math.floor(s / 60);
  return m ? `${m} min ${s % 60} sec` : `${s} sec`;
}

/** The next-action wording for a draft; `toFix` is how many points block approval. */
export function reviewCopy(toFix: number, needsReview: boolean): { title: string; text: string; button: string } {
  if (toFix > 0) {
    return {
      title: "Fix these points, then approve",
      text: `${toFix} ${toFix === 1 ? "thing" : "things"} to fix before this can be approved.`,
      button: "See what to fix",
    };
  }
  return {
    title: "Next: read it, then approve",
    text: needsReview
      ? "You sent this back. Fix the text or rewrite it, then approve it."
      : "Check the facts and the wording. Nothing goes on your site until you approve and publish.",
    button: "Go to approve",
  };
}

export type PublishChoice = { mode: "draft" | "publish"; label: string; confirm: string };

/** The publish buttons for a site: the main one does what the site's setting says. `siteType` is "" when unknown. */
export function publishChoices(
  siteType: string,
  publishMode: string,
): { main: PublishChoice; other: PublishChoice | null; text: string } {
  if (siteType === "wordpress") {
    const live: PublishChoice = {
      mode: "publish",
      label: "Publish live on your site",
      confirm: "Publish this article live on your site now? Visitors will be able to read it.",
    };
    const draft: PublishChoice = {
      mode: "draft",
      label: "Send to WordPress as a draft",
      confirm: "Send this article to WordPress as a draft? Visitors will not see it until you publish it there.",
    };
    return publishMode === "publish" || publishMode === "auto"
      ? { main: live, other: draft, text: "Approved. This site is set to publish live." }
      : { main: draft, other: live, text: "Approved. This site is set to send drafts to WordPress." };
  }
  if (siteType) {
    return {
      main: {
        mode: "publish",
        label: "Publish",
        confirm: "Publish this article now? Your site will be able to show it.",
      },
      other: null,
      text: "Approved. Publishing makes it available to your site.",
    };
  }
  return {
    main: { mode: "draft", label: "Publish", confirm: "Publish this article? A WordPress site gets it as a draft." },
    other: null,
    text: "Approved. Publishing sends it to your site. WordPress sites get it as a draft.",
  };
}

export interface UpNext {
  href: string;
  label: string;
  title: string;
  /** How many more wait after this one. */
  more: number;
}

/** Where to go after this article, so nobody has to return to a list: a draft to read, else a post to publish.
 * Only articles of the same site: another brand's drafts are not the next step here. */
export function upNext(
  articles: readonly { id: number; title: string; slug: string; status: string; site_slug: string; created_at?: string | null }[],
  current: { id: number; site: string },
): UpNext | null {
  const others = articles.filter((a) => a.id !== current.id && !!current.site && a.site_slug === current.site);
  const drafts = sortReviewQueue(others);
  const list = drafts.length ? drafts : others.filter((a) => a.status === "approved");
  const first = list[0];
  if (!first) return null;
  return {
    href: `/articles/${first.id}`,
    label: drafts.length ? "Next draft to read" : "Next post to publish",
    title: first.title || first.slug || `#${first.id}`,
    more: list.length - 1,
  };
}

/** What really happens to a new article on this site. `personApproves` is null when it could not be read. */
export function approvalPromise(
  level: "off" | "review" | "autopilot",
  personApproves: boolean | null,
  live: boolean,
): string {
  if (level === "off") return "Nothing is published by itself. You read it, approve it and publish it.";
  if (level === "review") return "You read and approve it before it is published.";
  const send = live ? "published" : "sent to your site as your publish setting says";
  if (personApproves === true) {
    return `This site is on Autopilot. It waits for your approval, then it is ${send} on schedule.`;
  }
  if (personApproves === false) {
    return `This site is on Autopilot. If the article passes every check, it is approved and ${send} on schedule without you reading it.`;
  }
  return "This site is on Autopilot. It may be approved and published without you reading it.";
}
