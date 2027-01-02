import Link from "next/link";
import { notFound } from "next/navigation";
import { engineView, engineCached, type ArticleList, type ArticleStats, type SiteHealth, type SiteList, type SiteSetup } from "@/lib/engine";
import { REVIEW_STATUSES } from "@/lib/review-queue";
import { requireSession } from "@/lib/session";
import { Alert, BTN_GHOST, BTN_PRIMARY, PageHeader, Pill, SectionCard, checkTier, fmtDate } from "@/lib/ui";
import { automationOf } from "@/lib/automation";
import { Activity, ArrowLeft, CheckCircle2, ChevronRight, Info, PenLine, Settings, TriangleAlert, XCircle } from "lucide-react";
import { shownStatus } from "@/lib/article-delivery";
import { SetupChecklist } from "./setup-checklist";
import { CadenceTelemetry } from "./site-settings-shared";

export const dynamic = "force-dynamic";

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-line bg-card p-4">
      <dt className="text-xs text-ink-dim">{label}</dt>
      <dd className="mt-1 font-mono text-2xl font-bold text-ink">{value}</dd>
    </div>
  );
}

function Finding({ tier, text }: { tier: "fail" | "warn" | "info"; text: string }) {
  const Icon = tier === "fail" ? XCircle : tier === "warn" ? TriangleAlert : Info;
  return (
    <li className="flex items-start gap-2 rounded-lg border border-line px-3 py-2 text-xs text-ink-dim">
      <Icon
        aria-hidden
        className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${tier === "fail" ? "text-rose-500" : tier === "warn" ? "text-amber-500" : "text-ink-faint"}`}
      />
      <span className="min-w-0 break-words">
        <span className="font-semibold">{tier === "fail" ? "Problem: " : tier === "warn" ? "Warning: " : "Note: "}</span>
        {text}
      </span>
    </li>
  );
}

export default async function SiteStatusPage({ params }: { params: Promise<{ slug: string }> }) {
  await requireSession();
  const { slug } = await params;
  const enc = encodeURIComponent(slug);

  let sites: SiteList | null = null;
  let loadErr = "";
  try {
    sites = await engineCached<SiteList>("/sites", 5_000);
  } catch (e) {
    loadErr = e instanceof Error ? e.message : String(e);
  }

  if (loadErr) {
    return (
      <div className="space-y-6">
        <PageHeader title={`Site ${slug}`} />
        <Alert tone="warn">Could not load sites: {loadErr}</Alert>
        <Link href="/sites" className="touch-h inline-flex items-center gap-1 text-xs text-accent hover:underline">
          <ArrowLeft className="h-3 w-3" aria-hidden /> Back to all sites
        </Link>
      </div>
    );
  }

  const site = sites?.sites.find((s) => s.slug === slug);
  if (!site) notFound();

  const [setup, health, articles, stats] = await Promise.all([
    engineView<SiteSetup>(`/sites/${enc}/setup`).catch(() => null),
    engineView<SiteHealth>(`/sites/${enc}/health`).catch(() => null),
    engineView<ArticleList>(`/articles?site_slug=${enc}&limit=6`).catch(() => null),
    engineView<ArticleStats>(`/articles/stats?site_slug=${enc}`).catch(() => null),
  ]);

  const byStatus = stats?.by_status;
  const count = (...keys: string[]) => (byStatus ? String(keys.reduce((n, k) => n + (byStatus[k] ?? 0), 0)) : "—");
  const settings = (site.settings ?? {}) as Record<string, unknown>;
  const frequency = String(settings.posting_frequency || health?.cadence?.frequency || "every_2_days");
  const problems = health ? health.critical.length + health.checks.filter((c) => checkTier(c) === "warn").length : 0;
  const latest = (articles?.articles ?? []).slice(0, 6);

  return (
    <div className="space-y-6">
      <Link href="/sites" className="touch-h inline-flex items-center gap-1 text-xs text-accent hover:underline">
        <ArrowLeft className="h-3 w-3" aria-hidden /> All sites
      </Link>
      <PageHeader
        title={site.name || site.slug}
        sub={<span className="break-all">{site.base_url || "No site address yet"}</span>}
        right={
          <>
            <Link href={`/articles/new?site=${enc}`} className={`touch-h ${BTN_PRIMARY}`}>
              <PenLine className="h-3.5 w-3.5" aria-hidden /> New article
            </Link>
            <Link href={`/sites/${enc}/settings`} className={`touch-h ${BTN_GHOST}`}>
              <Settings className="h-3.5 w-3.5" aria-hidden /> Settings
            </Link>
          </>
        }
      />

      <SetupChecklist setup={setup} slug={slug} />

      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="All articles" value={stats ? String(stats.total) : "—"} />
        <Stat label="Waiting for your review" value={count(...REVIEW_STATUSES)} />
        <Stat label="Approved, not published yet" value={count("approved")} />
        <Stat label="Published" value={count("published")} />
      </dl>

      <CadenceTelemetry
        frequency={frequency}
        cadence={health?.cadence}
        automation={automationOf(settings)}
        personApproves={setup?.person_approves ?? true}
      />

      <SectionCard
        title="Recent articles"
        right={
          <Link href={`/articles?site=${enc}`} className="touch-h inline-flex items-center text-xs text-accent hover:underline">
            View all
          </Link>
        }
      >
        {latest.length ? (
          <ul className="divide-y divide-line/60">
            {latest.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <Link href={`/articles/${a.id}`} className="touch-h inline-flex min-w-0 items-center text-sm text-ink hover:text-accent">
                  <span className="break-words">{a.title || `Article ${a.id}`}</span>
                </Link>
                <span className="flex items-center gap-3 text-xs text-ink-faint">
                  <Pill status={shownStatus(a)} />
                  {fmtDate(a.created_at)}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-ink-dim">
            {articles ? "No articles yet. Press New article to write the first one." : "Articles could not be loaded."}
          </p>
        )}
        <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 border-t border-line/60 pt-3 text-xs">
          {[
            { href: `/articles/keywords?site=${enc}`, label: "Keywords" },
            { href: `/publish?site=${enc}`, label: "Publish queue" },
            { href: `/insights?site=${enc}`, label: "Results" },
          ].map((l) => (
            <Link key={l.href} href={l.href} className="touch-h inline-flex items-center text-accent hover:underline">
              {l.label}
            </Link>
          ))}
        </p>
      </SectionCard>

      <details className="group rounded-xl border border-line bg-card">
        <summary className="touch-h flex cursor-pointer select-none items-center gap-2 px-5 py-3 text-sm font-medium text-ink-dim">
          <ChevronRight className="h-4 w-4 shrink-0 transition-transform group-open:rotate-90" aria-hidden />
          <Activity className="h-4 w-4 shrink-0 text-accent" aria-hidden />
          Technical checks
          <span className="text-xs text-ink-faint">
            {!health ? "(could not run)" : problems ? `(${problems} to look at)` : "(no problems found)"}
          </span>
        </summary>
        <div className="space-y-2 px-5 pb-4">
          {health ? (
            <>
              <p className="text-xs text-ink-faint">
                Publishing connection: {health.wp_configured ? "set up" : "not set up"}
              </p>
              <ul className="space-y-2">
                {health.critical.map((line) => (
                  <Finding key={`c-${line}`} tier="fail" text={line} />
                ))}
                {health.checks.map((line) => (
                  <Finding key={`k-${line}`} tier={checkTier(line)} text={line} />
                ))}
              </ul>
              {health.critical.length === 0 && health.checks.length === 0 ? (
                <p className="flex items-center gap-1.5 text-xs text-ink-dim">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" aria-hidden /> All checks passed.
                </p>
              ) : null}
            </>
          ) : (
            <p className="text-xs text-ink-faint">The checks could not run. Reload the page to try again.</p>
          )}
        </div>
      </details>
    </div>
  );
}
