// Chooses the one next step shown at the top of the Home page.
// Pure module (no React, no engine imports) so tests can import it directly.
// Priority order (first match wins):
//   engine down > site missing > no sites > some data failed > drafts waiting for review
//   > unfinished site setup > approved articles to publish > drafts being written
//   > briefs waiting to be written > keywords ready to brief > keywords to approve
//   > write a new article.

export type HomeNextStepTone = "action" | "warn" | "error";

export interface HomeNextStep {
  /** Which flow step (1 Plan, 2 Write, 3 Review, 4 Publish) to highlight. */
  stepNum?: number;
  title: string;
  hint?: string;
  cta: { href: string; label: string };
  secondary?: { href: string; label: string };
  tone: HomeNextStepTone;
}

export interface HomeNextStepInput {
  /** Site slug in scope, or "" for all sites. */
  site: string;
  engineError: boolean;
  siteMissing: boolean;
  totalSites: number;
  criticalFailure: boolean;
  /** Human list of datasets that failed to load, e.g. "articles and site health". */
  failedList: string;
  /** Finished drafts waiting for a decision (generated, needs_review, drafted). null = unknown. */
  reviewWaiting: number | null;
  /** First site in scope whose setup is not finished (engine said ready: false), or null. */
  unfinishedSite: { slug: string; name: string } | null;
  publishReady: number | null;
  /** Articles being written right now (status generating). */
  generating: number | null;
  /** Briefs waiting to be written: ledger briefs plus briefed articles. */
  briefsWaiting: number | null;
  /** Briefed articles only, so the link can open the filtered list. */
  briefedArticles: number | null;
  /** Keywords that are approved or queued and can be briefed. */
  briefable: number | null;
  /** Keywords found by research that nobody has approved yet. Used ones have an article and do not count. */
  keywordsToApprove: number | null;
  /** Retry link for engine and data errors (keeps scope and forces a fresh load). */
  retryHref: string;
  /** Adds the ?site= scope to an internal link. */
  scope: (href: string) => string;
}

function count(n: number): string {
  return n.toLocaleString("en-US");
}

export function chooseHomeNextStep(input: HomeNextStepInput): HomeNextStep {
  const { scope } = input;

  if (input.engineError) {
    return {
      title: "Engine is unreachable",
      hint: "The console couldn't load your sites from the engine. Check the engine connection, then retry.",
      cta: { href: input.retryHref, label: "Retry" },
      secondary: { href: "/engine", label: "AI & engine" },
      tone: "error",
    };
  }

  if (input.siteMissing) {
    return {
      title: `Site "${input.site}" was not found`,
      hint: "It may have been removed or renamed. View all sites or pick another one from the top bar.",
      cta: { href: "/?site=", label: "View all sites" },
      tone: "warn",
    };
  }

  if (input.totalSites === 0) {
    return {
      title: "Add your first site",
      hint: "Tell us which website the articles are for. We then walk you through the rest, one step at a time.",
      cta: { href: "/sites/new", label: "Add a site" },
      tone: "action",
    };
  }

  if (input.criticalFailure) {
    return {
      title: "Some dashboard data didn't load",
      hint: `Couldn't load ${input.failedList}. Missing counts show as a dash. Retry to refresh.`,
      cta: { href: input.retryHref, label: "Retry" },
      tone: "warn",
    };
  }

  const reviewWaiting = input.reviewWaiting ?? 0;
  if (reviewWaiting > 0) {
    return {
      stepNum: 3,
      title:
        reviewWaiting === 1
          ? "1 draft is waiting for review"
          : `${count(reviewWaiting)} drafts are waiting for review`,
      hint: "Check quality, then approve ready drafts or send them back for changes.",
      cta: {
        href: scope("/approvals"),
        label: reviewWaiting === 1 ? "Review draft" : "Review drafts",
      },
      tone: "action",
    };
  }

  if (input.unfinishedSite) {
    return {
      title: `Finish setting up ${input.unfinishedSite.name}`,
      hint: "A few short steps are left before posts can be written and published.",
      cta: {
        href: `/sites/${encodeURIComponent(input.unfinishedSite.slug)}/setup`,
        label: "Finish setup",
      },
      tone: "action",
    };
  }

  const publishReady = input.publishReady ?? 0;
  if (publishReady > 0) {
    return {
      stepNum: 4,
      title:
        publishReady === 1
          ? "1 approved article is ready to publish"
          : `${count(publishReady)} approved articles are ready to publish`,
      hint: "Publish them to your connected sites from the Publish page.",
      cta: { href: scope("/publish"), label: "Open Publish" },
      tone: "action",
    };
  }

  const generating = input.generating ?? 0;
  if (generating > 0) {
    return {
      stepNum: 2,
      title:
        generating === 1 ? "1 draft is being written" : `${count(generating)} drafts are being written`,
      hint: "Drafts are written in the background and move to Review when they are done.",
      cta: { href: scope("/articles"), label: "View articles" },
      tone: "action",
    };
  }

  const briefsWaiting = input.briefsWaiting ?? 0;
  if (briefsWaiting > 0) {
    const briefedArticles = input.briefedArticles ?? 0;
    return {
      stepNum: 2,
      title:
        briefsWaiting === 1
          ? "1 brief is waiting to be written"
          : `${count(briefsWaiting)} briefs are waiting to be written`,
      hint: "Use Write drafts below to start writing them.",
      cta:
        briefedArticles > 0
          ? { href: scope("/articles?status=briefed"), label: "Open briefed articles" }
          : { href: scope("/articles/briefs"), label: "Open briefs" },
      tone: "action",
    };
  }

  const briefable = input.briefable ?? 0;
  if (briefable > 0) {
    return {
      stepNum: 1,
      title:
        briefable === 1
          ? "1 keyword is ready to brief"
          : `${count(briefable)} keywords are ready to brief`,
      hint: "Approved and queued keywords are ready for the brief stage.",
      cta: { href: scope("/articles/keywords"), label: "Open keywords" },
      tone: "action",
    };
  }

  const toApprove = input.keywordsToApprove ?? 0;
  if (toApprove > 0) {
    return {
      stepNum: 1,
      title: toApprove === 1 ? "1 keyword is waiting for your choice" : `${count(toApprove)} keywords are waiting for your choice`,
      hint: "Approve the ones you want articles about. They then move on to a brief.",
      cta: { href: scope("/articles/keywords"), label: "Review keywords" },
      tone: "action",
    };
  }

  return {
    stepNum: 2,
    title: "Write a new article",
    hint: "Start a new article. It moves through briefing, writing and review.",
    cta: { href: scope("/articles/new"), label: "New article" },
    tone: "action",
  };
}
