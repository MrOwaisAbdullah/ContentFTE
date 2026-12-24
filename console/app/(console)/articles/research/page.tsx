import { Suspense } from "react";
import Link from "next/link";
import { withSite } from "@/lib/site-memory";
import { engine, engineCached, ResearchView, SiteList } from "@/lib/engine";
import { Empty, Pill } from "@/lib/ui";
import { ErrorState } from "@/components/error-state";
import { PlanHeader } from "@/components/plan-header";
import { ResearchSkeleton } from "@/components/skeletons";

export const dynamic = "force-dynamic";

export default async function ResearchPage({
  searchParams,
}: {
  searchParams: Promise<{ site?: string }>;
}) {
  const { site = "" } = await searchParams;
  return (
    <Suspense key={site} fallback={<ResearchSkeleton />}>
      <ResearchContent site={site} />
    </Suspense>
  );
}

async function ResearchContent({ site }: { site: string }) {
  let slug = site;
  let error = "";
  let sites: SiteList = { sites: [], count: 0 };
  let data: ResearchView | null = null;
  try {
    sites = await engineCached<SiteList>("/sites", 5_000);
    if (!slug && sites.sites.length === 1) slug = sites.sites[0].slug;
    if (slug) {
      data = await engine<ResearchView>(
        `/sites/${encodeURIComponent(slug)}/research?limit=200`,
      );
    }
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  // A brief is the next step only once there is something researched that has no brief yet.
  const ready = Boolean(data?.research.some((r) => r.summary && !r.generated));

  return (
    <div className="space-y-6">
      <PlanHeader
        current="research"
        title="Research"
        sub="What we found out about each keyword: what people want, how often they search and how hard it is to rank."
        site={slug}
        runs={[
          { stage: "research", label: "Research the next keywords", confirm: "Looks into the next keywords on this site's list. It uses AI credits.", from: "research", primary: Boolean(data?.research.length) && !ready },
          ...(data?.research.length ? [{ stage: "brief" as const, label: ready ? "Next: write a brief" : "Write a brief", confirm: "Turns the next finding into a brief. It uses AI credits.", from: "briefs" as const, primary: ready }] : []),
        ]}
      />

      {error ? (
        <ErrorState message={error} />
      ) : !slug && sites.sites.length > 1 ? (
        <div className="space-y-4 rounded-xl border border-dashed border-line bg-card/40 p-6 sm:p-8">
          <h2 className="font-headline text-[15px] font-semibold text-ink">Choose a site to view its research findings</h2>
          <div className="flex flex-wrap gap-2">
            {sites.sites.map((s) => (
              <Link
                key={s.slug}
                href={`/articles/research?site=${encodeURIComponent(s.slug)}`}
                scroll={false}
                className="touch-h inline-flex items-center rounded-lg border border-line bg-surface-container px-3 py-1.5 font-mono text-[12px] text-ink transition-colors hover:border-primary-container hover:text-primary-container"
              >
                {s.name || s.slug}
              </Link>
            ))}
          </div>
        </div>
      ) : !data || data.research.length === 0 ? (
        <Empty
          title="No research yet"
          hint="Add keywords first, then press Research the next keywords above."
          cta={{ href: withSite("/articles/keywords", slug), label: "Open keywords" }}
        />
      ) : (
        <div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="w-full min-w-[880px] text-sm">
            <thead className="border-b border-line text-left text-xs text-ink-faint">
              <tr>
                <th className="px-4 py-2.5">Keyword or topic</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Intent</th>
                <th className="px-4 py-2.5 text-right">Volume</th>
                <th className="px-4 py-2.5 text-right">Difficulty</th>
                <th className="px-4 py-2.5">Article written</th>
                <th className="px-4 py-2.5">Summary</th>
                <th className="px-4 py-2.5">Related keywords</th>
              </tr>
            </thead>
            <tbody>
              {data.research.map((r) => (
                <tr key={r.id} className="border-t border-line/60 first:border-t-0 hover:bg-surface/40">
                  <td className="px-4 py-2.5">
                    <span className="font-medium">{r.subject || r.keyword}</span>
                    {r.subject && r.primary_keyword ? (
                      <span className="block font-mono text-xs text-ink-faint">
                        targets: {r.primary_keyword}
                      </span>
                    ) : null}
                  </td>
                  <td className="px-4 py-2.5">
                    <Pill status={r.status} />
                  </td>
                  <td className="px-4 py-2.5 text-xs text-ink-dim">{r.intent}</td>
                  <td className="px-4 py-2.5 text-right text-xs">{r.volume || "-"}</td>
                  <td className="px-4 py-2.5 text-right text-xs">{r.difficulty || "-"}</td>
                  <td className="px-4 py-2.5 text-xs">
                    {r.generated ? (
                      <span className="font-medium text-emerald-300">yes</span>
                    ) : (
                      <span className="text-ink-faint">no</span>
                    )}
                  </td>
                  <td className="max-w-md truncate px-4 py-2.5 text-xs text-ink-dim" title={r.summary}>
                    {r.summary || "-"}
                  </td>
                  <td className="max-w-40 truncate px-4 py-2.5 font-mono text-xs text-ink-faint" title={r.secondary_keywords}>
                    {r.secondary_keywords || "-"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
