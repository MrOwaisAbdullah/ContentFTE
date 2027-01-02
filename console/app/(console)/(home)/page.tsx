import Link from "next/link";
import { engineView, engine, type ArticleList, type ArticleStats, type QueueView, type SearchConsoleView, type SiteHealth, type SiteList, type SiteSetup, type SpendSummary } from "@/lib/engine";
import { runStageAction } from "@/actions/stages";
import { approveArticleAction } from "@/actions/articles";
import { PendingButton } from "@/lib/interactive";
import { automationOf } from "@/lib/automation";
import { Alert, BTN_PRIMARY, PageHeader, Pill, fmtCost, fmtDate } from "@/lib/ui";
import {
  NextStepCard,
  OverviewStats,
  WorkflowFlow,
  type OverviewStat,
  type WorkflowStep,
  type WorkflowTone,
} from "@/components/interactive-overview-cards";
import { Freshness } from "@/components/freshness";
import { Glyph } from "@/components/glyph";
import { fmtNum, isWithinDays, rangeDays } from "@/lib/format";
import { REVIEW_STATUSES, sortReviewQueue } from "@/lib/review-queue";
import { chooseHomeNextStep } from "@/lib/home-next-step";
import { shownStatus } from "@/lib/article-delivery";
import { nameOf, siteNames } from "@/lib/site-names";

export const dynamic = "force-dynamic";

const RANGES = ["24h", "7d", "30d"] as const;
type RangeOption = (typeof RANGES)[number];
const RANGE_LABEL: Record<RangeOption, string> = { "24h": "24 hours", "7d": "7 days", "30d": "30 days" };
const RANGE_PHRASE: Record<RangeOption, string> = {
  "24h": "the last 24 hours",
  "7d": "the last 7 days",
  "30d": "the last 30 days",
};

/** How many sites get a setup check on the Home page (each is one engine request). */
const SETUP_CHECK_LIMIT = 5;

function normalizeRange(range: string): RangeOption {
  return (RANGES as readonly string[]).includes(range) ? (range as RangeOption) : "30d";
}

type Loaded<T> = { data: T | null; error: string | null };
type SiteLoaded<T> = Loaded<T> & { slug: string };

async function load<T>(path: string): Promise<Loaded<T>> {
  try {
    return { data: await engineView<T>(path), error: null };
  } catch (e) {
    return { data: null, error: e instanceof Error ? e.message : String(e) };
  }
}

/** Add/remove query params on an internal link while keeping its path and #hash. */
function withQuery(href: string, updates: Record<string, string | null>): string {
  const hashAt = href.indexOf("#");
  const beforeHash = hashAt === -1 ? href : href.slice(0, hashAt);
  const hash = hashAt === -1 ? "" : href.slice(hashAt);
  const queryAt = beforeHash.indexOf("?");
  const pathname = queryAt === -1 ? beforeHash : beforeHash.slice(0, queryAt);
  const params = new URLSearchParams(queryAt === -1 ? "" : beforeHash.slice(queryAt + 1));
  for (const [key, value] of Object.entries(updates)) {
    if (value == null || value === "") params.delete(key);
    else params.set(key, value);
  }
  const query = params.toString();
  return `${pathname}${query ? `?${query}` : ""}${hash}`;
}

function joinList(items: string[]): string {
  if (items.length <= 1) return items[0] ?? "";
  if (items.length === 2) return `${items[0]} and ${items[1]}`;
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

export default async function DashboardPage({
  searchParams,
}: {
  searchParams: Promise<{ site?: string; range?: string; err?: string }>;
}) {
  const { site = "", range = "30d", err = "" } = await searchParams;
  const activeRange = normalizeRange(range);
  const days = rangeDays(activeRange);

  /* Fetch the site list first. If the engine is unreachable, or the requested
     ?site= slug is not in the fleet, skip the second batch: fanning out against
     an unknown slug can only fail or return misleading fleet-wide numbers. */
  const sitesRes = await load<SiteList>("/sites");
  const engineError = sitesRes.error;
  const sites = sitesRes.data?.sites ?? [];
  const totalSites = sites.length;
  const names = siteNames(sites);
  const siteName = nameOf(names, site);
  /** Known to be empty: nothing can be written before a site exists. */
  const noSites = !engineError && totalSites === 0;
  const targetSites = site ? sites.filter((s) => s.slug === site) : sites;
  const siteMissing = !engineError && Boolean(site) && targetSites.length === 0;
  const dataLoadable = !engineError && !siteMissing;

  let statsRes: Loaded<ArticleStats> = { data: null, error: null };
  let articlesRes: Loaded<ArticleList> = { data: null, error: null };
  let spendRes: Loaded<SpendSummary> = { data: null, error: null };
  let gscRes: Loaded<SearchConsoleView> = { data: null, error: null };
  let queueRes: SiteLoaded<QueueView>[] = [];
  let healthRes: SiteLoaded<SiteHealth>[] = [];
  let setupRes: ({ slug: string; name: string; unfinished: boolean } | null)[] = [];

  if (dataLoadable) {
    const statsPath = `/articles/stats?since_days=${days}${
      site ? `&site_slug=${encodeURIComponent(site)}` : ""
    }`;
    const articlesPath = `/articles?limit=500${
      site ? `&site_slug=${encodeURIComponent(site)}` : ""
    }`;
    const spendPath = site
      ? `/spend/summary?site_slug=${encodeURIComponent(site)}`
      : "/spend/summary";

    const [statsR, articlesR, spendR, gscR, queueR, healthR, setupR] = await Promise.all([
      load<ArticleStats>(statsPath),
      load<ArticleList>(articlesPath),
      load<SpendSummary>(spendPath),
      load<SearchConsoleView>("/search-console"),
      Promise.all(
        targetSites.map(async (s) => ({
          slug: s.slug,
          ...(await load<QueueView>(
            `/sites/${encodeURIComponent(s.slug)}/queue?limit=1`,
          )),
        })),
      ),
      Promise.all(
        targetSites.map(async (s) => ({
          slug: s.slug,
          ...(await load<SiteHealth>(`/sites/${encodeURIComponent(s.slug)}/health`)),
        })),
      ),
      // Setup check for the first few sites only. A failed check is ignored, not reported.
      Promise.all(
        targetSites.slice(0, SETUP_CHECK_LIMIT).map(async (s) => {
          try {
            const setup = await engineView<SiteSetup>(`/sites/${encodeURIComponent(s.slug)}/setup`);
            return { slug: s.slug, name: s.name || s.slug, unfinished: setup.ready === false };
          } catch {
            return null;
          }
        }),
      ),
    ]);

    statsRes = statsR;
    articlesRes = articlesR;
    spendRes = spendR;
    gscRes = gscR;
    queueRes = queueR;
    healthRes = healthR;
    setupRes = setupR;
  }

  /* ── article counters (aggregate stats first, loaded list as fallback) ── */

  const stats = statsRes.data;
  const rawArticles = articlesRes.data?.articles ?? null;
  const scopedArticles = rawArticles
    ? site
      ? rawArticles.filter((a) => a.site_slug === site)
      : rawArticles
    : null;

  const statusCount = (status: string): number | null => {
    if (stats) return stats.by_status?.[status] ?? 0;
    if (scopedArticles) return scopedArticles.filter((a) => a.status === status).length;
    return null;
  };

  const totalArticles = stats ? stats.total : scopedArticles ? scopedArticles.length : null;
  // Drafts waiting for review: generated, needs_review and drafted. Only `generating` is still being written.
  const reviewParts = REVIEW_STATUSES.map((status) => statusCount(status));
  const awaiting = reviewParts.every((n) => n != null)
    ? reviewParts.reduce<number>((sum, n) => sum + (n ?? 0), 0)
    : null;
  const generatingCount = statusCount("generating");
  const draftCount = generatingCount;
  const flaggedCount = statusCount("needs_review");
  const briefedArticleCount = statusCount("briefed");
  const publishReady = statusCount("approved");
  // Only posts that really are on a site count as published.
  const publishedCount = stats?.by_delivery
    ? stats.by_delivery.live
    : scopedArticles
      ? scopedArticles.filter((a) => shownStatus(a) === "published").length
      : statusCount("published");
  const wpDrafts = stats?.by_delivery?.draft ?? 0;
  const notSent = stats?.by_delivery?.failed ?? 0;

  const mediaCount = scopedArticles
    ? scopedArticles.filter((a) => (a.images ?? 0) > 0).length
    : null;

  const inRangeCreated = stats
    ? stats.in_range?.created ?? 0
    : scopedArticles
      ? scopedArticles.filter((a) => isWithinDays(a.created_at, days)).length
      : null;
  const inRangePublished = stats
    ? stats.in_range?.published ?? 0
    : scopedArticles
      ? scopedArticles.filter(
          (a) =>
            shownStatus(a) === "published" && isWithinDays(a.published_at ?? a.created_at, days),
        ).length
      : null;

  const fallbackAvgQuality = (() => {
    if (!scopedArticles) return null;
    const scored = scopedArticles.filter((a) => a.quality != null);
    if (scored.length === 0) return null;
    return Math.round(
      scored.reduce((sum, a) => sum + Number(a.quality), 0) / scored.length,
    );
  })();
  const avgQuality = stats ? stats.avg_quality : fallbackAvgQuality;
  const avgQualityLabel =
    avgQuality == null
      ? null
      : Number.isInteger(avgQuality)
        ? String(avgQuality)
        : avgQuality.toFixed(1);

  /* ── keywords (summed across every site in scope) ─────────────────────── */

  const queueFailed = queueRes.some((q) => q.error != null);
  const ledgerAvailable = dataLoadable && !queueFailed;
  const ledgerCounts: Record<string, number> = {};
  if (ledgerAvailable) {
    for (const q of queueRes) {
      for (const [key, value] of Object.entries(q.data?.counts ?? {})) {
        ledgerCounts[key] = (ledgerCounts[key] ?? 0) + (Number(value) || 0);
      }
    }
  }
  const totalKeywords = ledgerAvailable
    ? Object.values(ledgerCounts).reduce((sum, n) => sum + n, 0)
    : null;
  const ledgerBriefed = ledgerAvailable ? ledgerCounts.briefed ?? 0 : null;
  const briefableKeywords = ledgerAvailable
    ? (ledgerCounts.approved ?? 0) + (ledgerCounts.queued ?? 0)
    : null;
  const briefsWaiting =
    ledgerBriefed != null && briefedArticleCount != null
      ? ledgerBriefed + briefedArticleCount
      : null;

  /* ── site health (a failed load is reported below; the setup check drives the sites figure) ── */

  const healthFailed = healthRes.some((h) => h.error != null);

  /* ── setup progress: sites that finished setup, from the setup check (first few sites only) ── */

  const setupChecked = setupRes.filter((s): s is NonNullable<typeof s> => s != null);
  const setupDone = setupChecked.filter((s) => !s.unfinished).length;
  const setupAllChecked =
    dataLoadable && targetSites.length > 0 && setupChecked.length === targetSites.length;

  /* ── partial / critical failures ──────────────────────────────────────── */

  const statsFailed = statsRes.error != null;
  const articlesFailed = articlesRes.error != null;
  const criticalFailure =
    dataLoadable && ((statsFailed && articlesFailed) || queueFailed || healthFailed);

  const failedDatasets: string[] = [];
  if (statsFailed) failedDatasets.push("article counts");
  if (articlesFailed) failedDatasets.push("articles");
  if (queueFailed) failedDatasets.push("keyword counts");
  if (healthFailed) failedDatasets.push("site health");
  if (spendRes.error) failedDatasets.push("spend");
  if (gscRes.error) failedDatasets.push("Search Console");

  /* ── search console + spend ───────────────────────────────────────────── */

  const scopedGsc = (gscRes.data?.sites ?? []).filter((s) => !site || s.slug === site);
  const gscConnected = scopedGsc.filter((s) => s.connected === true).length;
  const gscSummary = gscRes.error
    ? "Search Console unavailable"
    : gscRes.data
      ? gscConnected > 0
        ? `Search Console ${gscConnected}/${targetSites.length} connected`
        : "Search Console not connected"
      : "Search Console —";
  const wtdFmt = spendRes.data ? fmtCost(spendRes.data.wtd_usd) : "—";

  // Same rule as the scheduler (lib/automation.ts): publish_mode alone never made anything publish by itself.
  const autoPublishSites = targetSites.filter(
    (s) => automationOf(s.settings as Record<string, unknown>) === "autopilot",
  ).length;
  const autoPublishLabel =
    engineError || siteMissing
      ? "Autopilot —"
      : autoPublishSites > 0
        ? `Autopilot: ${autoPublishSites} site${autoPublishSites === 1 ? "" : "s"}`
        : "Autopilot off";

  // First site in scope whose setup is not finished (the engine says ready: false).
  const unfinishedSite = setupRes.find((s) => s?.unfinished) ?? null;

  /* ── links (every internal link keeps the ?site= scope) ───────────────── */

  const withSite = (href: string) => withQuery(href, { site: site || null });
  const withRange = (r: RangeOption) => withQuery("/", { site: site || null, range: r });
  const retryHref = withQuery("/", {
    site: site || null,
    range: activeRange,
    r: String(Date.now()),
  });

  /* ── next step: one clear action, in priority order (lib/home-next-step.ts) ── */

  const nextStep = chooseHomeNextStep({
    site,
    engineError: engineError != null,
    siteMissing,
    totalSites,
    criticalFailure,
    failedList: joinList(failedDatasets),
    reviewWaiting: awaiting,
    unfinishedSite,
    publishReady,
    generating: generatingCount,
    briefsWaiting,
    briefedArticles: briefedArticleCount,
    briefable: briefableKeywords,
    keywordsToApprove: ledgerAvailable ? ledgerCounts.researched ?? 0 : null,
    retryHref,
    scope: withSite,
  });

  /* ── stat strip ───────────────────────────────────────────────────────── */

  const sitesValue = engineError || siteMissing ? "—" : site ? "1" : fmtNum(totalSites);
  const sitesHint = engineError
    ? "Can't reach the service"
    : siteMissing
      ? "Site not found"
      : targetSites.length === 0
        ? "None connected"
        : setupChecked.length === 0
          ? "Setup status unavailable"
          : site
            ? setupDone === 1
              ? "Set up"
              : "Setup not finished"
            : setupAllChecked
              ? `${fmtNum(setupDone)} of ${targetSites.length} set up`
              : `${fmtNum(setupDone)} of ${setupChecked.length} checked set up`;
  const sitesTone: OverviewStat["tone"] =
    !engineError && !siteMissing && setupAllChecked && setupDone === targetSites.length
      ? "live"
      : "default";
  const sitesHref = site && !siteMissing ? `/sites/${encodeURIComponent(site)}` : "/sites";

  const articlesValue = totalArticles == null ? "—" : fmtNum(totalArticles);
  const articlesHint =
    totalArticles == null
      ? "Unavailable"
      : inRangeCreated != null
        ? `${fmtNum(inRangeCreated)} created in ${RANGE_PHRASE[activeRange]}`
        : "All-time total";

  const publishedValue = publishedCount == null ? "—" : fmtNum(publishedCount);
  const publishedHint =
    publishedCount == null
      ? "Unavailable"
      : notSent > 0
        ? `${fmtNum(notSent)} did not reach the site`
        : wpDrafts > 0
          ? `${fmtNum(wpDrafts)} waiting as a draft in WordPress`
      : inRangePublished != null
        ? `${fmtNum(inRangePublished)} in ${RANGE_PHRASE[activeRange]}`
        : "Live on your sites";

  const statsStrip: OverviewStat[] = [
    {
      label: "Sites",
      value: sitesValue,
      hint: sitesHint,
      href: sitesHref,
      icon: "domain",
      tone: sitesTone,
      ariaLabel: `Sites: ${sitesValue}. ${sitesHint}. Open ${
        site && !siteMissing ? "site settings" : "sites"
      }.`,
    },
    {
      label: "Articles",
      value: articlesValue,
      hint: articlesHint,
      href: withSite("/articles"),
      icon: "text_snippet",
      ariaLabel: `Articles: ${articlesValue}. ${articlesHint}. Open articles.`,
    },
    {
      label: "Published",
      value: publishedValue,
      hint: publishedHint,
      href: withQuery("/articles", { site: site || null, status: "published" }),
      icon: "send",
      ariaLabel: `Published: ${publishedValue}. ${publishedHint}. Open published articles.`,
    },
  ];

  /* ── flow: Plan → Write → Review → Publish ────────────────────────────── */

  const stepTone = (known: boolean, active: boolean): WorkflowTone =>
    !known ? "unknown" : active ? "live" : "idle";

  const keywordHint =
    totalKeywords == null
      ? "Keywords unavailable"
      : briefableKeywords != null && briefableKeywords > 0
        ? `${fmtNum(briefableKeywords)} ready to brief`
        : totalKeywords === 0
          ? "No keywords yet"
          : ledgerCounts.researched
            ? `${fmtNum(ledgerCounts.researched)} to approve`
            : "All used";

  const writeHint =
    draftCount == null
      ? "Unavailable"
      : draftCount > 0
        ? `${fmtNum(draftCount)} being written`
        : briefsWaiting != null && briefsWaiting > 0
          ? briefsWaiting === 1 ? "1 brief waiting" : `${fmtNum(briefsWaiting)} briefs waiting`
          : "Nothing in progress";

  const reviewStepHint =
    awaiting == null
      ? "Unavailable"
      : awaiting === 0
        ? "All clear"
        : flaggedCount != null && flaggedCount > 0
          ? `${fmtNum(flaggedCount)} flagged`
          : "Waiting for your decision";

  const publishHint =
    publishReady == null
      ? "Unavailable"
      : publishReady > 0
        ? "Ready to publish"
        : publishedCount != null && publishedCount > 0
          ? `${fmtNum(publishedCount)} published`
          : "Nothing ready";

  const steps: WorkflowStep[] = [
    {
      step: 1,
      label: "Plan",
      href: withSite("/articles/keywords"),
      value: totalKeywords == null ? "—" : fmtNum(totalKeywords),
      hint: keywordHint,
      icon: "key",
      tone: stepTone(totalKeywords != null, (totalKeywords ?? 0) > 0),
    },
    {
      step: 2,
      label: "Write",
      href: withSite("/articles"),
      value: draftCount == null ? "—" : fmtNum(draftCount),
      hint: writeHint,
      icon: "edit_note",
      tone: stepTone(draftCount != null, (draftCount ?? 0) > 0),
    },
    {
      step: 3,
      label: "Review",
      href: withSite("/approvals"),
      value: awaiting == null ? "—" : fmtNum(awaiting),
      hint: reviewStepHint,
      icon: "fact_check",
      tone: stepTone(awaiting != null, (awaiting ?? 0) > 0),
    },
    {
      step: 4,
      label: "Publish",
      href: withSite("/publish"),
      value: publishReady == null ? "—" : fmtNum(publishReady),
      hint: publishHint,
      icon: "send",
      tone: stepTone(publishReady != null, (publishReady ?? 0) > 0),
    },
  ];

  /* ── lower sections data ──────────────────────────────────────────────── */

  const recentArticles = scopedArticles
    ? [...scopedArticles]
        .sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""))
        .slice(0, 5)
    : null;

  // The oldest draft that is flagged for changes comes first, then the oldest waiting draft.
  const attentionArticle = sortReviewQueue(scopedArticles ?? [])[0] ?? null;

  const actionsDisabled = Boolean(engineError) || siteMissing || totalSites === 0;
  const quickNote = engineError
    ? "Can't reach the service. Actions are off until it reconnects."
    : siteMissing
      ? "Site not found. Pick another site from the top bar to run these steps."
      : totalSites === 0
        ? "Add a site before running these steps."
        : site
          ? `Runs for ${siteName}. Each run uses AI credits.`
          : "Runs across all sites. Each run uses AI credits.";

  const autopilotHref =
    site && !siteMissing ? `/sites/${encodeURIComponent(site)}/settings?tab=cadence` : "/sites";

  const rangeControls = (
    <div
      role="group"
      aria-label="Time range"
      className="inline-flex rounded-lg border border-line bg-surface-lowest p-0.5 font-mono text-[11px]"
    >
      {RANGES.map((r) => (
        <Link
          key={r}
          href={withRange(r)}
          aria-current={activeRange === r ? "true" : undefined}
          className={`rounded-md px-2.5 py-1 transition-colors ${
            activeRange === r
              ? "bg-surface-container font-semibold text-ink shadow-xs"
              : "text-ink-dim hover:text-ink"
          }`}
        >
          {RANGE_LABEL[r]}
        </Link>
      ))}
    </div>
  );

  const nowIso = new Date().toISOString();

  return (
    <div className="space-y-5">
      <PageHeader
        title="Home"
        sub={
          site ? (
            <>
              Progress for <span className="font-medium text-ink">{siteName}</span>.{" "}
              <Link href="/?site=" className="font-medium text-primary-container hover:underline">
                View all sites
              </Link>
            </>
          ) : (
            <>Your content at a glance. Start with the next step below.</>
          )
        }
        meta={
          <>
            <Freshness at={nowIso} ok={!engineError} />
            <span aria-hidden>·</span>
            <Link href={withSite("/insights")} className="hover:text-ink hover:underline">
              {gscSummary}
            </Link>
            {avgQualityLabel != null ? (
              <>
                <span aria-hidden>·</span>
                <span>Avg quality {avgQualityLabel}/100</span>
              </>
            ) : null}
            <span aria-hidden>·</span>
            <span>Spend this week {wtdFmt}</span>
            {mediaCount != null ? (
              <>
                <span aria-hidden>·</span>
                <span>{fmtNum(mediaCount)} with images</span>
              </>
            ) : null}
          </>
        }
        right={
          <>
            {noSites ? null : (
              <Link href={withSite("/articles/new")} className={`${BTN_PRIMARY} px-3.5 py-2 text-[12px]`}>
                <Glyph name="add" size={14} />
                New article
              </Link>
            )}
            <Link
              href={autopilotHref}
              className="flex items-center gap-1.5 rounded-lg border border-line bg-surface-container/60 px-2.5 py-1.5 font-mono text-[11px] text-ink-dim transition-colors hover:border-ink-faint hover:text-ink"
              title={
                engineError || siteMissing
                  ? "Auto-publish status unavailable"
                  : autoPublishSites > 0
                    ? `${autoPublishSites} site${
                        autoPublishSites === 1 ? "" : "s"
                      } publish without manual approval`
                    : "All sites wait for manual approval before publishing"
              }
            >
              <span
                aria-hidden
                className={`h-1.5 w-1.5 rounded-full ${
                  autoPublishSites > 0 && !engineError && !siteMissing
                    ? "bg-tertiary"
                    : "bg-ink-faint"
                }`}
              />
              <span>{autoPublishLabel}</span>
            </Link>
          </>
        }
      />

      {err || engineError || siteMissing || failedDatasets.length > 0 ? (
        <div className="space-y-2">
          {err ? <Alert tone="error">{err}</Alert> : null}
          {engineError ? (
            <Alert tone="error">
              Can&apos;t reach the service: {engineError}.{" "}
              <Link href={retryHref} className="font-semibold underline underline-offset-2">
                Retry
              </Link>
            </Alert>
          ) : null}
          {siteMissing ? (
            <Alert tone="warn">
              Site &quot;{site}&quot; isn&apos;t in your sites.{" "}
              <Link href="/?site=" className="font-semibold underline underline-offset-2">
                View all sites
              </Link>
            </Alert>
          ) : null}
          {failedDatasets.length > 0 ? (
            <Alert tone="warn">
              Partial data: couldn&apos;t load {joinList(failedDatasets)}. Unavailable counts
              show as a dash.{" "}
              <Link href={retryHref} className="font-semibold underline underline-offset-2">
                Retry
              </Link>
            </Alert>
          ) : null}
        </div>
      ) : null}

      <NextStepCard nextStep={nextStep} />

      <WorkflowFlow steps={steps} highlightStep={nextStep.stepNum} />

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
        {/* Recent articles */}
        <section
          aria-labelledby="recent-heading"
          className="overflow-hidden rounded-xl border border-line bg-surface-lowest shadow-xs lg:col-span-7"
        >
          <header className="flex items-center justify-between gap-3 border-b border-line/70 px-4 py-2.5">
            <h2
              id="recent-heading"
              className="flex items-center gap-2 font-headline text-[14px] font-semibold text-ink"
            >
              <Glyph name="history" size={17} className="text-primary-container" />
              Recent articles
            </h2>
            <Link
              href={withSite("/articles")}
              className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
            >
              View all articles
              <Glyph name="arrow_forward" size={13} />
            </Link>
          </header>

          {recentArticles === null ? (
            <div className="px-4 py-8 text-center font-mono text-[12px] text-ink-faint">
              Recent articles unavailable. The article list didn&apos;t load.
            </div>
          ) : recentArticles.length === 0 ? (
            <div className="flex flex-col items-center gap-2 px-4 py-8 text-center">
              <p className="font-mono text-[12px] text-ink-faint">
                {noSites ? "No articles yet. Add your site first." : "No articles yet. Start your first one."}
              </p>
              <Link
                href={noSites ? "/sites/new" : withSite("/articles/new")}
                className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
              >
                {noSites ? "Add a site" : "New article"}
                <Glyph name="arrow_forward" size={13} />
              </Link>
            </div>
          ) : (
            <ul className="divide-y divide-line/60">
              {recentArticles.map((art) => {
                const title = art.title || art.slug || `Article #${art.id}`;
                const when = fmtDate(art.published_at ?? art.created_at);
                return (
                  <li
                    key={art.id}
                    className="relative flex items-center justify-between gap-3 px-4 py-2.5 transition-colors hover:bg-surface-low/70"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 sm:flex-nowrap">
                        <Pill status={shownStatus(art)} />
                        <Link
                          href={`/articles/${art.id}`}
                          className="min-w-0 truncate text-[13px] font-semibold text-ink transition-colors after:absolute after:inset-0 after:content-[''] hover:text-primary-container"
                        >
                          {title}
                        </Link>
                      </div>
                      <p className="mt-1 truncate font-mono text-[10.5px] text-ink-faint">
                        {nameOf(names, art.site_slug)} · {when}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2.5 text-right font-mono text-[10.5px] text-ink-faint">
                      <div>
                        <p className="text-ink-dim">
                          {art.word_count ? `${fmtNum(art.word_count)} words` : "—"}
                        </p>
                        <p>
                          {art.quality != null
                            ? `Quality ${Math.round(art.quality)}/100`
                            : "Not scored"}
                        </p>
                      </div>
                      <Glyph name="open_in_new" size={15} className="text-ink-faint" />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <div className="space-y-5 lg:col-span-5">
          {/* Waiting for review */}
          <section
            aria-labelledby="review-heading"
            className="overflow-hidden rounded-xl border border-line bg-surface-lowest shadow-xs"
          >
            <header className="flex items-center justify-between gap-3 border-b border-line/70 px-4 py-2.5">
              <h2
                id="review-heading"
                className="flex items-center gap-2 font-headline text-[14px] font-semibold text-ink"
              >
                <Glyph name="shield" size={17} className="text-primary-container" />
                Waiting for your review
              </h2>
              {awaiting != null && awaiting > 0 ? (
                <span className="rounded-full border border-primary-container/30 bg-primary-container/10 px-2 py-0.5 font-mono text-[10px] font-semibold text-primary-container">
                  {fmtNum(awaiting)} waiting
                </span>
              ) : awaiting === 0 ? (
                <span className="rounded-full border border-line bg-surface-container/60 px-2 py-0.5 font-mono text-[10px] font-medium text-ink-faint">
                  Clear
                </span>
              ) : (
                <span className="font-mono text-[10px] text-ink-faint">Unavailable</span>
              )}
            </header>

            <div className="p-4">
              {scopedArticles === null ? (
                <div className="space-y-2">
                  <p className="text-[12px] leading-relaxed text-ink-dim">
                    Review list unavailable. The article list didn&apos;t load.
                  </p>
                  <Link
                    href={withSite("/approvals")}
                    className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
                  >
                    Open Review
                    <Glyph name="arrow_forward" size={13} />
                  </Link>
                </div>
              ) : attentionArticle ? (
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <Pill status={attentionArticle.status} />
                    <span className="rounded border border-primary-container/20 bg-primary-container/10 px-2 py-0.5 font-mono text-[10px] font-medium text-primary-container">
                      Quality:{" "}
                      {attentionArticle.quality != null
                        ? `${Math.round(attentionArticle.quality)}/100`
                        : "Not scored"}
                    </span>
                  </div>
                  <div>
                    <Link
                      href={`/articles/${attentionArticle.id}`}
                      className="block text-[13px] font-semibold leading-snug text-ink transition-colors hover:text-primary-container"
                    >
                      {attentionArticle.title ||
                        attentionArticle.slug ||
                        `Article #${attentionArticle.id}`}
                    </Link>
                    <p className="mt-1 truncate font-mono text-[10.5px] text-ink-faint">
                      {nameOf(names, attentionArticle.site_slug)} · {fmtDate(attentionArticle.created_at)}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Link
                      href={`/articles/${attentionArticle.id}`}
                      className="flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg bg-primary-container text-[12px] font-semibold text-on-primary-container shadow-xs transition-all hover:brightness-110 active:scale-[0.98]"
                    >
                      Read and decide
                    </Link>
                    <form action={approveArticleAction}>
                      <input type="hidden" name="id" value={String(attentionArticle.id)} />
                      <input type="hidden" name="approved" value="1" />
                      <input type="hidden" name="from" value="/" />
                      <PendingButton
                        confirmTitle="Approve article"
                        confirmMessage={`Approve "${
                          attentionArticle.title || `#${attentionArticle.id}`
                        }"? It moves to Publish.`}
                        confirmButtonLabel="Approve"
                        pendingLabel="Approving…"
                        className="inline-flex h-8 items-center justify-center rounded-lg border border-line bg-surface-container/60 px-3 gap-1.5 text-[12px] text-ink-dim transition-colors hover:bg-surface-high hover:text-ink"
                        leftIcon={<Glyph name="check_circle" size={15} />}
                      >
                        Approve
                      </PendingButton>
                    </form>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <Link
                      href={withSite("/approvals")}
                      className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
                    >
                      Open Review
                      <Glyph name="arrow_forward" size={13} />
                    </Link>
                    {awaiting != null && awaiting > 1 ? (
                      <span className="font-mono text-[10.5px] text-ink-faint">
                        +{fmtNum(awaiting - 1)} more waiting
                      </span>
                    ) : null}
                  </div>
                </div>
              ) : awaiting != null && awaiting > 0 ? (
                <div className="space-y-2">
                  <p className="text-[12px] leading-relaxed text-ink-dim">
                    {fmtNum(awaiting)} article{awaiting === 1 ? "" : "s"} waiting for your
                    decision. Open Review to go through them.
                  </p>
                  <Link
                    href={withSite("/approvals")}
                    className="inline-flex h-8 items-center justify-center gap-1.5 rounded-lg bg-primary-container px-3.5 text-[12px] font-semibold text-on-primary-container shadow-xs transition-all hover:brightness-110"
                  >
                    Open Review
                    <Glyph name="arrow_forward" size={14} />
                  </Link>
                </div>
              ) : (
                <div className="flex items-start gap-2.5">
                  <Glyph name="verified" size={18} className="mt-0.5 shrink-0 text-tertiary" />
                  <div>
                    <p className="text-[13px] font-semibold text-ink">
                      Nothing waiting for review
                    </p>
                    <p className="mt-0.5 text-[12px] leading-relaxed text-ink-dim">
                      New drafts show up here when they need your decision.{" "}
                      <Link
                        href={withSite("/approvals")}
                        className="font-medium text-primary-container hover:underline"
                      >
                        Open Review
                      </Link>
                    </p>
                  </div>
                </div>
              )}
            </div>
          </section>

          {/* Quick actions */}
          <section
            aria-labelledby="quick-heading"
            className="overflow-hidden rounded-xl border border-line bg-surface-lowest shadow-xs"
          >
            <header className="flex items-center justify-between gap-3 border-b border-line/70 px-4 py-2.5">
              <h2
                id="quick-heading"
                className="flex items-center gap-2 font-headline text-[14px] font-semibold text-ink"
              >
                <Glyph name="bolt" size={17} className="text-primary-container" />
                Quick actions
              </h2>
              <Link
                href={withSite("/logs?kind=stage")}
                className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
              >
                All runs
                <Glyph name="arrow_forward" size={13} />
              </Link>
            </header>
            <div className="space-y-2.5 p-4">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <form action={runStageAction}>
                  <input type="hidden" name="stage" value="research" />
                  <input type="hidden" name="from" value="research" />
                  <input type="hidden" name="site" value={site} />
                  <PendingButton
                    confirmTitle="Run research"
                    confirmMessage="Run the research step now? It uses AI credits."
                    confirmButtonLabel="Run"
                    confirmVariant="primary"
                    pendingLabel="Starting…"
                    disabled={actionsDisabled}
                    className="flex h-9 w-full items-center justify-center gap-1.5 rounded-lg border border-line bg-surface-container/60 px-3 font-mono text-[11px] font-medium text-ink transition-colors hover:bg-surface-high disabled:cursor-not-allowed disabled:opacity-50"
                    leftIcon={
                      <Glyph name="manage_search" size={15} className="text-primary-container" />
                    }
                  >
                    Run research
                  </PendingButton>
                </form>
                <form action={runStageAction}>
                  <input type="hidden" name="stage" value="content" />
                  <input type="hidden" name="site" value={site} />
                  <PendingButton
                    confirmTitle="Write drafts"
                    confirmMessage="Write drafts now? It uses AI and image credits."
                    confirmButtonLabel="Run"
                    confirmVariant="primary"
                    pendingLabel="Starting…"
                    disabled={actionsDisabled}
                    className="flex h-9 w-full items-center justify-center gap-1.5 rounded-lg border border-line bg-surface-container/60 px-3 font-mono text-[11px] font-medium text-ink transition-colors hover:bg-surface-high disabled:cursor-not-allowed disabled:opacity-50"
                    leftIcon={<Glyph name="edit_note" size={15} className="text-tertiary" />}
                  >
                    Write drafts
                  </PendingButton>
                </form>
              </div>
              <p className="font-mono text-[10px] leading-relaxed text-ink-faint">
                {quickNote}
              </p>
            </div>
          </section>
        </div>
      </div>

      <OverviewStats stats={statsStrip} columns={3} controls={rangeControls} />
    </div>
  );
}
