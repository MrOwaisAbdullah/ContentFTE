import Link from "next/link";
import {
  engine,
  type ArticleList,
  type ArticleStats,
  type QueueView,
  type SearchConsoleView,
  type SiteHealth,
  type SiteList,
  type SpendSummary,
} from "@/lib/engine";
import { runStageAction } from "@/actions/stages";
import { approveArticleAction } from "@/actions/articles";
import { PendingButton } from "@/lib/interactive";
import { automationOf } from "@/lib/automation";
import { Alert, PageHeader, Pill, checkTier, fmtCost, fmtDate } from "@/lib/ui";
import {
  OverviewStats,
  WorkflowFlow,
  type OverviewStat,
  type WorkflowNextStep,
  type WorkflowStep,
  type WorkflowTone,
} from "@/components/interactive-overview-cards";
import { Freshness } from "@/components/freshness";
import { Glyph } from "@/components/glyph";
import { fmtNum, isWithinDays, rangeDays } from "@/lib/format";

export const dynamic = "force-dynamic";

const RANGES = ["24h", "7d", "30d"] as const;
type RangeOption = (typeof RANGES)[number];

function normalizeRange(range: string): RangeOption {
  return (RANGES as readonly string[]).includes(range) ? (range as RangeOption) : "30d";
}

type Loaded<T> = { data: T | null; error: string | null };
type SiteLoaded<T> = Loaded<T> & { slug: string };

async function load<T>(path: string): Promise<Loaded<T>> {
  try {
    return { data: await engine<T>(path), error: null };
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
  const targetSites = site ? sites.filter((s) => s.slug === site) : sites;
  const siteMissing = !engineError && Boolean(site) && targetSites.length === 0;
  const dataLoadable = !engineError && !siteMissing;

  let statsRes: Loaded<ArticleStats> = { data: null, error: null };
  let articlesRes: Loaded<ArticleList> = { data: null, error: null };
  let spendRes: Loaded<SpendSummary> = { data: null, error: null };
  let gscRes: Loaded<SearchConsoleView> = { data: null, error: null };
  let queueRes: SiteLoaded<QueueView>[] = [];
  let healthRes: SiteLoaded<SiteHealth>[] = [];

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

    const [statsR, articlesR, spendR, gscR, queueR, healthR] = await Promise.all([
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
    ]);

    statsRes = statsR;
    articlesRes = articlesR;
    spendRes = spendR;
    gscRes = gscR;
    queueRes = queueR;
    healthRes = healthR;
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
  const generatingCount = statusCount("generating");
  const draftedCount = statusCount("drafted");
  const draftCount =
    generatingCount != null && draftedCount != null ? generatingCount + draftedCount : null;
  const generatedCount = statusCount("generated");
  const flaggedCount = statusCount("needs_review");
  const awaiting =
    generatedCount != null && flaggedCount != null ? generatedCount + flaggedCount : null;
  const briefedArticleCount = statusCount("briefed");
  const publishReady = statusCount("approved");
  const publishedCount = statusCount("published");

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
            a.status === "published" && isWithinDays(a.published_at ?? a.created_at, days),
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

  /* ── keyword ledger (summed across every site in scope) ──────────────── */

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

  /* ── site health ──────────────────────────────────────────────────────── */

  const healthFailed = healthRes.some((h) => h.error != null);
  const healthAvailable =
    dataLoadable &&
    targetSites.length > 0 &&
    healthRes.length === targetSites.length &&
    healthRes.every((h) => h.error == null && h.data != null);
  const healthySites = healthAvailable
    ? healthRes.filter((h) => {
        const data = h.data;
        if (!data) return false;
        return (
          (data.critical ?? []).length === 0 &&
          !(data.checks ?? []).some((c) => checkTier(c) === "warn")
        );
      }).length
    : null;

  /* ── partial / critical failures ──────────────────────────────────────── */

  const statsFailed = statsRes.error != null;
  const articlesFailed = articlesRes.error != null;
  const criticalFailure =
    dataLoadable && ((statsFailed && articlesFailed) || queueFailed || healthFailed);

  const failedDatasets: string[] = [];
  if (statsFailed) failedDatasets.push("article stats");
  if (articlesFailed) failedDatasets.push("articles");
  if (queueFailed) failedDatasets.push("keyword ledger");
  if (healthFailed) failedDatasets.push("site health");
  if (spendRes.error) failedDatasets.push("spend");
  if (gscRes.error) failedDatasets.push("Search Console");

  /* ── search console + spend ───────────────────────────────────────────── */

  const scopedGsc = (gscRes.data?.sites ?? []).filter((s) => !site || s.slug === site);
  const gscConnected = scopedGsc.filter((s) => s.connected === true).length;
  const gscSummary = gscRes.error
    ? "GSC unavailable"
    : gscRes.data
      ? gscConnected > 0
        ? `GSC ${gscConnected}/${targetSites.length} connected`
        : "GSC not connected"
      : "GSC —";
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

  /* ── links (every internal link keeps the ?site= scope) ───────────────── */

  const withSite = (href: string) => withQuery(href, { site: site || null });
  const withRange = (r: RangeOption) => withQuery("/", { site: site || null, range: r });
  const retryHref = withQuery("/", {
    site: site || null,
    range: activeRange,
    r: String(Date.now()),
  });

  /* ── next step: one clear action, in priority order ───────────────────── */

  let nextStep: WorkflowNextStep;
  if (engineError) {
    nextStep = {
      title: "Engine is unreachable",
      hint: "The console couldn't load the fleet from the engine. Check the engine connection, then retry.",
      cta: { href: retryHref, label: "Retry" },
      secondary: { href: "/engine", label: "Engine settings" },
      tone: "error",
    };
  } else if (siteMissing) {
    nextStep = {
      title: `Site "${site}" is not in this fleet`,
      hint: "It may have been removed or renamed. View all sites or pick another one from the top bar.",
      cta: { href: "/", label: "View all sites" },
      tone: "warn",
    };
  } else if (totalSites === 0) {
    nextStep = {
      title: "Add your first site",
      hint: "Connect a WordPress or custom site to start tracking keywords and publishing.",
      cta: { href: withSite("/sites#provision-form"), label: "Add a site" },
      tone: "action",
    };
  } else if (criticalFailure) {
    nextStep = {
      title: "Some dashboard data didn't load",
      hint: `Couldn't load ${joinList(failedDatasets)}. Missing counts show as —; retry to refresh.`,
      cta: { href: retryHref, label: "Retry" },
      tone: "warn",
    };
  } else if (awaiting != null && awaiting > 0) {
    nextStep = {
      stepNum: 5,
      title:
        awaiting === 1
          ? "1 draft is waiting for review"
          : `${fmtNum(awaiting)} drafts are waiting for review`,
      hint: "Check quality, then approve ready drafts or send them back for changes.",
      cta: { href: withSite("/approvals"), label: awaiting === 1 ? "Review draft" : "Review drafts" },
      tone: "action",
    };
  } else if (publishReady != null && publishReady > 0) {
    nextStep = {
      stepNum: 6,
      title:
        publishReady === 1
          ? "1 approved article is ready to publish"
          : `${fmtNum(publishReady)} approved articles are ready to publish`,
      hint: "Dispatch them to your connected delivery targets from the publish queue.",
      cta: { href: withSite("/publish"), label: "Open publish queue" },
      tone: "action",
    };
  } else if (generatingCount != null && generatingCount > 0) {
    nextStep = {
      stepNum: 3,
      title:
        generatingCount === 1
          ? "1 draft is generating"
          : `${fmtNum(generatingCount)} drafts are generating`,
      hint: "Drafts are being written in the background. The pipeline shows them as they land.",
      cta: { href: withSite("/articles"), label: "View pipeline" },
      tone: "action",
    };
  } else if (briefsWaiting != null && briefsWaiting > 0) {
    nextStep = {
      stepNum: 2,
      title:
        briefsWaiting === 1
          ? "1 brief is waiting to be drafted"
          : `${fmtNum(briefsWaiting)} briefs are waiting to be drafted`,
      hint: "Open a brief to generate its draft, or use the quick Drafts trigger below.",
      cta: { href: withSite("/articles/briefs"), label: "Open briefs" },
      tone: "action",
    };
  } else if (draftedCount != null && draftedCount > 0) {
    nextStep = {
      stepNum: 3,
      title:
        draftedCount === 1
          ? "1 drafted article is waiting"
          : `${fmtNum(draftedCount)} drafted articles are waiting`,
      hint: "Open a draft in the pipeline to check its quality, approve it, or send it back.",
      cta: { href: withSite("/articles"), label: "Open pipeline" },
      tone: "action",
    };
  } else if (briefableKeywords != null && briefableKeywords > 0) {
    nextStep = {
      stepNum: 1,
      title:
        briefableKeywords === 1
          ? "1 keyword is ready to brief"
          : `${fmtNum(briefableKeywords)} keywords are ready to brief`,
      hint: "Approved and queued keywords are ready for the brief stage.",
      cta: { href: withSite("/articles/keywords"), label: "Open keywords" },
      tone: "action",
    };
  } else if (totalKeywords != null && totalKeywords > 0) {
    nextStep = {
      stepNum: 1,
      title: "Approve a keyword to brief",
      hint: "Tracked keywords are in the ledger, but none are approved or queued for a brief yet.",
      cta: { href: withSite("/articles/keywords"), label: "Review keywords" },
      tone: "action",
    };
  } else {
    nextStep = {
      stepNum: 1,
      title: "Add a keyword to start the workflow",
      hint: "Every article starts from a tracked keyword. Research or add one on the Keywords page.",
      cta: { href: withSite("/articles/keywords"), label: "Add a keyword" },
      tone: "action",
    };
  }

  /* ── stat strip ───────────────────────────────────────────────────────── */

  const sitesValue = engineError || siteMissing ? "—" : site ? "1" : fmtNum(totalSites);
  const sitesHint = engineError
    ? "Engine offline"
    : siteMissing
      ? "Site not found"
      : healthySites == null
        ? "Health unavailable"
        : targetSites.length === 0
          ? "None connected"
          : site
            ? healthySites === 1
              ? "Healthy"
              : "Needs attention"
            : `${fmtNum(healthySites)} of ${targetSites.length} healthy`;
  const sitesTone: OverviewStat["tone"] =
    !engineError &&
    !siteMissing &&
    targetSites.length > 0 &&
    healthySites === targetSites.length
      ? "live"
      : "default";
  const sitesHref = site && !siteMissing ? `/sites/${encodeURIComponent(site)}` : "/sites";

  const articlesValue = totalArticles == null ? "—" : fmtNum(totalArticles);
  const articlesHint =
    totalArticles == null
      ? "Unavailable"
      : inRangeCreated != null
        ? `${fmtNum(inRangeCreated)} created in ${activeRange}`
        : "All-time total";

  const awaitingValue = awaiting == null ? "—" : fmtNum(awaiting);
  const reviewHint =
    awaiting == null
      ? "Unavailable"
      : awaiting === 0
        ? "All clear"
        : flaggedCount != null && flaggedCount > 0
          ? `${fmtNum(flaggedCount)} flagged for review`
          : "Awaiting decision";

  const publishedValue = publishedCount == null ? "—" : fmtNum(publishedCount);
  const publishedHint =
    publishedCount == null
      ? "Unavailable"
      : inRangePublished != null
        ? `${fmtNum(inRangePublished)} in ${activeRange}`
        : "Live on delivery targets";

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
      ariaLabel: `Articles: ${articlesValue}. ${articlesHint}. Open the article pipeline.`,
    },
    {
      label: "Needs review",
      value: awaitingValue,
      hint: reviewHint,
      href: withSite("/approvals"),
      icon: "fact_check",
      tone: awaiting != null && awaiting > 0 ? "action" : "default",
      ariaLabel: `Needs review: ${awaitingValue}. ${reviewHint}. Open approvals.`,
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

  /* ── workflow step tiles ──────────────────────────────────────────────── */

  const stepTone = (known: boolean, active: boolean): WorkflowTone =>
    !known ? "unknown" : active ? "live" : "idle";

  const keywordHint =
    totalKeywords == null
      ? "Ledger unavailable"
      : briefableKeywords != null && briefableKeywords > 0
        ? `${fmtNum(briefableKeywords)} ready to brief`
        : totalKeywords === 0
          ? "No keywords yet"
          : "None ready to brief";

  const briefsHint =
    briefsWaiting == null
      ? "Ledger unavailable"
      : briefsWaiting > 0
        ? "Waiting to draft"
        : "Nothing waiting";

  const hasGenerating = generatingCount != null && generatingCount > 0;
  const hasDrafted = draftedCount != null && draftedCount > 0;
  const draftsHint =
    draftCount == null
      ? "Unavailable"
      : hasGenerating && hasDrafted
        ? `${fmtNum(generatingCount)} generating · ${fmtNum(draftedCount)} drafted`
        : hasGenerating
          ? `${fmtNum(generatingCount)} generating`
          : hasDrafted
            ? `${fmtNum(draftedCount)} drafted`
            : "No drafts in progress";

  const mediaHint =
    mediaCount == null
      ? "Unavailable"
      : mediaCount > 0
        ? "Staged on articles"
        : "No staged art";

  const reviewStepHint =
    awaiting == null
      ? "Unavailable"
      : awaiting === 0
        ? "All clear"
        : flaggedCount != null && flaggedCount > 0
          ? `${fmtNum(flaggedCount)} flagged`
          : "Awaiting decision";

  const publishHint =
    publishReady == null
      ? "Unavailable"
      : publishReady > 0
        ? "Ready to dispatch"
        : publishedCount != null && publishedCount > 0
          ? `${fmtNum(publishedCount)} published`
          : "Nothing ready";

  const steps: WorkflowStep[] = [
    {
      step: 1,
      label: "Keywords",
      href: withSite("/articles/keywords"),
      value: totalKeywords == null ? "—" : fmtNum(totalKeywords),
      hint: keywordHint,
      icon: "key",
      tone: stepTone(totalKeywords != null, (totalKeywords ?? 0) > 0),
    },
    {
      step: 2,
      label: "Briefs",
      href: withSite("/articles/briefs"),
      value: briefsWaiting == null ? "—" : fmtNum(briefsWaiting),
      hint: briefsHint,
      icon: "description",
      tone: stepTone(briefsWaiting != null, (briefsWaiting ?? 0) > 0),
    },
    {
      step: 3,
      label: "Drafts",
      href: withSite("/articles"),
      value: draftCount == null ? "—" : fmtNum(draftCount),
      hint: draftsHint,
      icon: "edit_note",
      tone: stepTone(draftCount != null, (draftCount ?? 0) > 0),
    },
    {
      step: 4,
      label: "Media",
      href: withSite("/media"),
      value: mediaCount == null ? "—" : fmtNum(mediaCount),
      hint: mediaHint,
      icon: "perm_media",
      tone: stepTone(mediaCount != null, (mediaCount ?? 0) > 0),
    },
    {
      step: 5,
      label: "Review",
      href: withSite("/approvals"),
      value: awaiting == null ? "—" : fmtNum(awaiting),
      hint: reviewStepHint,
      icon: "fact_check",
      tone: stepTone(awaiting != null, (awaiting ?? 0) > 0),
    },
    {
      step: 6,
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

  const attentionArticle =
    (scopedArticles ?? [])
      .filter((a) => a.status === "generated" || a.status === "needs_review")
      .sort((a, b) => {
        const rank = (status: string) => (status === "needs_review" ? 0 : 1);
        return (
          rank(a.status) - rank(b.status) ||
          (a.created_at || "").localeCompare(b.created_at || "")
        );
      })[0] ?? null;

  const actionsDisabled = Boolean(engineError) || siteMissing || totalSites === 0;
  const quickNote = engineError
    ? "Engine offline — actions are disabled until the engine reconnects."
    : siteMissing
      ? "Site not found — pick another site from the top bar to run stages."
      : totalSites === 0
        ? "Add a site before running stages."
        : site
          ? `Runs for ${site}. Each run spends model credits.`
          : "Runs across all sites. Each run spends model credits.";

  const nowIso = new Date().toISOString();

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Operator console"
        title={site ? `${site} Overview` : "Fleet Overview"}
        sub={
          site ? (
            <>
              Health and publishing flow for{" "}
              <span className="font-medium text-ink">{site}</span>.{" "}
              <Link href="/" className="font-medium text-primary-container hover:underline">
                View all sites
              </Link>
            </>
          ) : (
            <>
              Follow every article from keyword to publish. Start with the next step; every
              stage opens its workspace.
            </>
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
            <span>WTD spend {wtdFmt}</span>
          </>
        }
        right={
          <>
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
                  {r}
                </Link>
              ))}
            </div>
            <div
              className="flex items-center gap-1.5 rounded-lg border border-line bg-surface-container/60 px-2.5 py-1.5 font-mono text-[11px] text-ink-dim"
              title={
                engineError || siteMissing
                  ? "Auto-publish status unavailable"
                  : autoPublishSites > 0
                    ? `${autoPublishSites} site${
                        autoPublishSites === 1 ? "" : "s"
                      } publish without manual approval`
                    : "All sites wait for manual approval before dispatch"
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
            </div>
          </>
        }
      />

      {err || engineError || siteMissing || failedDatasets.length > 0 ? (
        <div className="space-y-2">
          {err ? <Alert tone="error">{err}</Alert> : null}
          {engineError ? (
            <Alert tone="error">
              Fleet engine unreachable: {engineError}.{" "}
              <Link href={retryHref} className="font-semibold underline underline-offset-2">
                Retry
              </Link>
            </Alert>
          ) : null}
          {siteMissing ? (
            <Alert tone="warn">
              Site &quot;{site}&quot; isn&apos;t in the loaded fleet.{" "}
              <Link href="/" className="font-semibold underline underline-offset-2">
                View all sites
              </Link>
            </Alert>
          ) : null}
          {failedDatasets.length > 0 ? (
            <Alert tone="warn">
              Partial data: couldn&apos;t load {joinList(failedDatasets)}. Unavailable counts
              show as —.{" "}
              <Link href={retryHref} className="font-semibold underline underline-offset-2">
                Retry
              </Link>
            </Alert>
          ) : null}
        </div>
      ) : null}

      <OverviewStats stats={statsStrip} />

      <WorkflowFlow steps={steps} nextStep={nextStep} />

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-12">
        {/* Recent dispatches */}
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
              Recent dispatches
            </h2>
            <Link
              href={withSite("/articles")}
              className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
            >
              View pipeline
              <Glyph name="arrow_forward" size={13} />
            </Link>
          </header>

          {recentArticles === null ? (
            <div className="px-4 py-8 text-center font-mono text-[12px] text-ink-faint">
              Recent dispatches unavailable — the article list didn&apos;t load.
            </div>
          ) : recentArticles.length === 0 ? (
            <div className="flex flex-col items-center gap-2 px-4 py-8 text-center">
              <p className="font-mono text-[12px] text-ink-faint">
                No articles yet. Add a keyword to start the workflow.
              </p>
              <Link
                href={withSite("/articles/keywords")}
                className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
              >
                Open keywords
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
                      <div className="flex min-w-0 items-center gap-2">
                        <Pill status={art.status} />
                        <Link
                          href={`/articles/${art.id}`}
                          className="min-w-0 truncate text-[13px] font-semibold text-ink transition-colors after:absolute after:inset-0 after:content-[''] hover:text-primary-container"
                        >
                          {title}
                        </Link>
                      </div>
                      <p className="mt-1 truncate font-mono text-[10.5px] text-ink-faint">
                        {art.site_slug} · {when}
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
          {/* Needs your review */}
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
                Needs your review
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
                    Review queue unavailable — the article list didn&apos;t load.
                  </p>
                  <Link
                    href={withSite("/approvals")}
                    className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
                  >
                    Open approvals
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
                      {attentionArticle.site_slug} · {fmtDate(attentionArticle.created_at)}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <form action={approveArticleAction} className="flex-1">
                      <input type="hidden" name="id" value={String(attentionArticle.id)} />
                      <input type="hidden" name="approved" value="1" />
                      <input type="hidden" name="from" value="/" />
                      <PendingButton
                        confirmTitle="Approve article"
                        confirmMessage={`Approve "${
                          attentionArticle.title || `#${attentionArticle.id}`
                        }"? It moves to the publish queue.`}
                        confirmButtonLabel="Approve"
                        pendingLabel="Approving…"
                        className="flex h-8 w-full items-center justify-center gap-1.5 rounded-lg bg-primary-container text-[12px] font-semibold text-on-primary-container shadow-xs transition-all hover:brightness-110 active:scale-[0.98]"
                        leftIcon={<Glyph name="check_circle" size={15} />}
                      >
                        Approve
                      </PendingButton>
                    </form>
                    <Link
                      href={`/articles/${attentionArticle.id}`}
                      className="inline-flex h-8 items-center justify-center rounded-lg border border-line bg-surface-container/60 px-3 font-mono text-[11px] text-ink-dim transition-colors hover:bg-surface-high hover:text-ink"
                    >
                      Review
                    </Link>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <Link
                      href={withSite("/approvals")}
                      className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
                    >
                      Open approvals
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
                    {fmtNum(awaiting)} article{awaiting === 1 ? "" : "s"} waiting for an
                    editorial decision. Open the approvals queue to review them.
                  </p>
                  <Link
                    href={withSite("/approvals")}
                    className="inline-flex h-8 items-center justify-center gap-1.5 rounded-lg bg-primary-container px-3.5 text-[12px] font-semibold text-on-primary-container shadow-xs transition-all hover:brightness-110"
                  >
                    Open approvals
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
                      New drafts show up here when they need an editorial decision.{" "}
                      <Link
                        href={withSite("/approvals")}
                        className="font-medium text-primary-container hover:underline"
                      >
                        Open approvals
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
                href={withSite("/stages")}
                className="inline-flex items-center gap-1 font-mono text-[11px] font-medium text-primary-container hover:underline"
              >
                All stages
                <Glyph name="arrow_forward" size={13} />
              </Link>
            </header>
            <div className="space-y-2.5 p-4">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <form action={runStageAction}>
                  <input type="hidden" name="stage" value="research" />
                  <input type="hidden" name="site" value={site} />
                  <PendingButton
                    confirmTitle="Run Research stage"
                    confirmMessage="Run the research stage now? It spends model credits."
                    confirmButtonLabel="Run"
                    confirmVariant="primary"
                    pendingLabel="Starting…"
                    disabled={actionsDisabled}
                    className="flex h-9 w-full items-center justify-center gap-1.5 rounded-lg border border-line bg-surface-container/60 px-3 font-mono text-[11px] font-medium text-ink transition-colors hover:bg-surface-high disabled:cursor-not-allowed disabled:opacity-50"
                    leftIcon={
                      <Glyph name="manage_search" size={15} className="text-primary-container" />
                    }
                  >
                    Research
                  </PendingButton>
                </form>
                <form action={runStageAction}>
                  <input type="hidden" name="stage" value="content" />
                  <input type="hidden" name="site" value={site} />
                  <PendingButton
                    confirmTitle="Run Content stage"
                    confirmMessage="Generate drafts now? It spends LLM and image credits."
                    confirmButtonLabel="Run"
                    confirmVariant="primary"
                    pendingLabel="Starting…"
                    disabled={actionsDisabled}
                    className="flex h-9 w-full items-center justify-center gap-1.5 rounded-lg border border-line bg-surface-container/60 px-3 font-mono text-[11px] font-medium text-ink transition-colors hover:bg-surface-high disabled:cursor-not-allowed disabled:opacity-50"
                    leftIcon={<Glyph name="edit_note" size={15} className="text-tertiary" />}
                  >
                    Drafts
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
    </div>
  );
}
