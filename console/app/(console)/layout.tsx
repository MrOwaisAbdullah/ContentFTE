import { requireSession } from "@/lib/session";
import { currentInstance, registry } from "@/lib/instances";
import { engineCached, type ArticleList, type ArticleStats, type SiteList } from "@/lib/engine";
import { ConsoleShell } from "@/lib/shell";
import { Toaster } from "@/lib/toast";
import { FlashToaster } from "@/components/flash-toaster";
import { InstanceStamp } from "@/components/instance-stamp";
import { reviewWaitingCount } from "@/lib/review-queue";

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
        articles={recentArticles}
        user={{ name: user.name, role: user.role }}
      >
        {children}
      </ConsoleShell>
      <Toaster />
      <FlashToaster />
      <InstanceStamp instance={current.name} />
    </>
  );
}
