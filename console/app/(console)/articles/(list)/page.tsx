import { Suspense } from "react";
import Link from "next/link";
import { engineView, engineCached, ArticleList, type SiteList } from "@/lib/engine";
import { Alert, BTN_PRIMARY, PageHeader } from "@/lib/ui";
import { Glyph } from "@/components/glyph";
import { ErrorState } from "@/components/error-state";
import { PipelineSkeleton } from "@/components/skeletons";
import { ArticlesTable } from "../table";
import { nameOf, siteNames } from "@/lib/site-names";
import { currentInstance } from "@/lib/instances";
import { currentUser } from "@/lib/session";
import { roleAllows } from "@/lib/users";

export const dynamic = "force-dynamic";

/** Link to the New article page, keeping the ?site= scope when one is picked. */
function newArticleHref(site: string): string {
  return site ? `/articles/new?site=${encodeURIComponent(site)}` : "/articles/new";
}

export default async function ArticlesPage({
  searchParams,
}: {
  searchParams: Promise<{ status?: string; site?: string; err?: string }>;
}) {
  const { status = "", site = "", err = "" } = await searchParams;
  return (
    <Suspense key={`${status}:${site}`} fallback={<PipelineSkeleton />}>
      <ArticlesContent status={status} site={site} err={err} />
    </Suspense>
  );
}

async function ArticlesContent({
  status,
  site,
  err,
}: {
  status: string;
  site: string;
  err: string;
}) {
  let list: ArticleList | null = null;
  let error = "";
  const sites = await engineCached<SiteList>("/sites", 5_000).catch(() => null);
  const names = siteNames(sites?.sites ?? []);
  const [user, instance] = await Promise.all([currentUser(), currentInstance()]);

  try {
    const qs = new URLSearchParams({ limit: "500" });
    if (status) qs.set("status", status);
    if (site) qs.set("site_slug", site);
    list = await engineView<ArticleList>(`/articles?${qs}`);
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Articles"
        sub={
          site
            ? `Every article for ${nameOf(names, site)}: briefs, drafts, approved and published.`
            : "Every article across all sites: briefs, drafts, approved and published."
        }
        right={
          <Link href={newArticleHref(site)} className={`${BTN_PRIMARY} px-3.5 py-2 text-[12px]`}>
            <Glyph name="add" size={14} />
            New article
          </Link>
        }
      />

      {err ? <Alert tone="error">{err}</Alert> : null}
      {error ? <ErrorState message={error} /> : null}

      <ArticlesTable
        articles={list?.articles ?? []}
        names={names}
        initialStatus={status}
        instance={instance.name}
        canEdit={!!user && roleAllows(user.role, "reviewer")}
        canDelete={!!user && roleAllows(user.role, "owner")}
      />
    </div>
  );
}
