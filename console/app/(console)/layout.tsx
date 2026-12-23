import { Suspense } from "react";
import { cookies } from "next/headers";
import { requireSession } from "@/lib/session";
import { currentInstance, registry } from "@/lib/instances";
import { engineCached, type ArticleList, type ArticleStats, type SiteList, type SiteSetup } from "@/lib/engine";
import { ConsoleShell } from "@/lib/shell";
import { Toaster } from "@/lib/toast";
import { FlashToaster } from "@/components/flash-toaster";
import { SetupReminder } from "@/components/setup-reminder";
import { InstanceStamp } from "@/components/instance-stamp";
import { reviewWaitingCount } from "@/lib/review-queue";
import { SITE_COOKIE } from "@/lib/site-memory";
import { setupStepHref, setupView } from "./sites/[slug]/setup-steps";

/** Enough for one operator's sites without asking the engine about a whole fleet on every page. */
const REMINDER_SITES = 8;

/** Loaded after the page: a slow or failed setup check never holds the console back. */
async function SetupReminderLoader({ sites }: { sites: { slug: string; name: string }[] }) {
  const checked = await Promise.all(
    sites.slice(0, REMINDER_SITES).map(async (site) => {
      const setup = await engineCached<SiteSetup>(`/sites/${encodeURIComponent(site.slug)}/setup`, 10_000).catch(() => null);
      if (!setup || setup.ready) return [];
      const { items, done, total } = setupView(setup, site.slug);
      const next = items.find((i) => i.state === "next");
      return next ? [{ ...site, done, total, next: next.title, href: setupStepHref(site.slug, next.key) }] : [];
    }),
  );
  return <SetupReminder unfinished={checked.flat()} />;
}

export default async function ConsoleLayout({ children }: { children: React.ReactNode }) {
  const user = await requireSession();
  // One parallel batch. The article list for the command palette used to be awaited
  // AFTER this batch, so every navigation paid for two sequential engine round-trips.
  const [instances, current, sitesRes, statsRes, recentRes] = await Promise.all([
    registry(),
    currentInstance(),
    engineCached<SiteList>("/sites", 5_000).catch(() => null),
    engineCached<ArticleStats>("/articles/stats", 2_000).catch(() => null),
    engineCached<ArticleList>("/articles?limit=100", 2_000).catch(() => null),
  ]);

  const sites = (sitesRes?.sites ?? []).map((s) => ({ slug: s.slug, name: s.name || s.slug }));
  // Finished drafts waiting for review: generated, needs_review and drafted (see lib/review-queue.ts).
  const approvalsCount = reviewWaitingCount(statsRes?.by_status ?? {});
  const publishCount = statsRes?.by_status?.approved ?? 0;
  // An engine from before `review` was added sends none: then the badges keep counting every site.
  const perSite = statsRes?.sites ?? [];
  const countsBySite = perSite.every((s) => typeof s.review === "number")
    ? Object.fromEntries(perSite.map((s) => [s.slug, { approvals: s.review ?? 0, publish: s.approved }]))
    : undefined;
  const rememberedSite = (await cookies()).get(SITE_COOKIE)?.value ?? "";

  // recent articles for the command palette (UX-16)
  const recentArticles = recentRes
    ?.articles.map((a) => ({ id: a.id, title: a.title, slug: a.slug, site: a.site_slug, status: a.status })) ?? [];

  return (
    <>
      <ConsoleShell
        sites={sites}
        instances={instances.map((i) => i.name)}
        currentInstance={current.name}
        engineOk={sitesRes !== null}
        approvalsCount={approvalsCount}
        publishCount={publishCount}
        countsBySite={countsBySite}
        rememberedSite={rememberedSite}
        articles={recentArticles}
        user={{ name: user.name, role: user.role }}
        notice={
          user.role === "owner" ? (
            <Suspense fallback={null}>
              <SetupReminderLoader sites={sites} />
            </Suspense>
          ) : null
        }
      >
        {children}
      </ConsoleShell>
      <Toaster />
      <FlashToaster />
      <InstanceStamp instance={current.name} />
    </>
  );
}
