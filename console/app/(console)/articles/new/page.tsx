import { engineCached, type SiteList } from "@/lib/engine";
import { Empty, PageHeader } from "@/lib/ui";
import { ErrorState } from "@/components/error-state";
import { automationOf } from "@/lib/automation";
import { NewArticleForm, type SiteChoice } from "./new-article-form";

export const dynamic = "force-dynamic";

export default async function NewArticlePage({ searchParams }: { searchParams: Promise<{ site?: string }> }) {
  const { site = "" } = await searchParams;
  let sites: SiteChoice[] = [];
  let error = "";
  try {
    const res = await engineCached<SiteList>("/sites", 5_000);
    sites = res.sites.map((s) => ({
      slug: s.slug,
      name: s.name || s.slug,
      automation: automationOf(s.settings),
      live: String(s.settings?.publish_mode || s.publish_mode || "") === "publish",
    }));
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  const initialSite = sites.some((s) => s.slug === site) ? site : sites.length === 1 ? sites[0].slug : "";

  return (
    <div className="space-y-5">
      <PageHeader title="New article" sub="Three short steps. Nothing is written until you press Write it now." />
      {error ? (
        <ErrorState message={error} />
      ) : sites.length === 0 ? (
        <Empty
          title="Add a site first"
          hint="An article belongs to a site. Add yours, then come back here."
          cta={{ href: "/sites/new", label: "Add a site" }}
        />
      ) : (
        <NewArticleForm sites={sites} initialSite={initialSite} />
      )}
    </div>
  );
}
