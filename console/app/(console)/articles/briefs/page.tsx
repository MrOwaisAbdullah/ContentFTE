import { Suspense } from "react";
import Link from "next/link";
import { engine, engineCached, BriefsView, SiteList } from "@/lib/engine";
import { Empty, PageHeader, Pill } from "@/lib/ui";
import { ErrorState } from "@/components/error-state";
import { PersistedDetails } from "@/components/persisted-details";
import { BriefsSkeleton } from "@/components/skeletons";
import { ScrollText } from "lucide-react";

export const dynamic = "force-dynamic";

export default async function BriefsPage({
  searchParams,
}: {
  searchParams: Promise<{ site?: string }>;
}) {
  const { site = "" } = await searchParams;
  return (
    <Suspense key={site} fallback={<BriefsSkeleton />}>
      <BriefsContent site={site} />
    </Suspense>
  );
}

async function BriefsContent({ site }: { site: string }) {
  let slug = site;
  let error = "";
  let sites: SiteList = { sites: [], count: 0 };
  let data: BriefsView | null = null;
  try {
    sites = await engineCached<SiteList>("/sites", 5_000);
    if (!slug && sites.sites.length === 1) slug = sites.sites[0].slug;
    if (slug) {
      data = await engine<BriefsView>(`/sites/${encodeURIComponent(slug)}/briefs?limit=200`);
    }
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Briefs — content_briefs sheet ${slug ? `· ${slug}` : ""}`}
        sub="only rows that carry a brief · next briefable stays on the dashboard"
      />

      {error ? (
        <ErrorState message={error} />
      ) : !slug && sites.sites.length > 1 ? (
        <div className="space-y-4 rounded-xl border border-dashed border-line bg-card/40 p-6 sm:p-8">
          <h2 className="font-headline text-[15px] font-semibold text-ink">Choose a site to view its briefs</h2>
          <div className="flex flex-wrap gap-2">
            {sites.sites.map((s) => (
              <Link
                key={s.slug}
                href={`/articles/briefs?site=${encodeURIComponent(s.slug)}`}
                scroll={false}
                className="touch-h inline-flex items-center rounded-lg border border-line bg-surface-container px-3 py-1.5 font-mono text-[12px] text-ink transition-colors hover:border-primary-container hover:text-primary-container"
              >
                {s.name || s.slug}
              </Link>
            ))}
          </div>
        </div>
      ) : !data || data.briefs.length === 0 ? (
        <Empty
          icon={ScrollText}
          title="No briefs yet"
          hint="Run the brief stage — it turns the next research finding into a full content brief with FAQs and sources."
          cta={{ href: "/stages", label: "Run stages" }}
        />
      ) : (
        <div className="space-y-3">
          {data.briefs.map((b) => (
            <PersistedDetails
              key={b.id}
              id={`brief:${b.id}`}
              className="group rounded-xl border border-line bg-card px-4 py-3 open:bg-card"
            >
              <summary className="touch-h flex cursor-pointer list-none flex-wrap items-center gap-x-1.5 gap-y-1 text-sm [&::-webkit-details-marker]:hidden">
                <span className="font-medium text-ink">{b.keyword}</span>{" "}
                <Pill status={b.status} />
                <span className="ml-1 text-xs text-ink-dim">{b.intent}</span>
                {b.summary ? (
                  <span className="ml-2 text-xs text-ink-faint">— {b.summary}</span>
                ) : null}
              </summary>
              <div className="mt-3 space-y-3 text-sm">
                <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-page p-3 text-xs text-ink-dim">
                  {b.brief}
                </pre>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <h3 className="text-xs font-medium uppercase tracking-wide text-ink-faint">FAQs</h3>
                    <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap text-xs text-ink-dim">
                      {b.faqs || "—"}
                    </pre>
                  </div>
                  <div>
                    <h3 className="text-xs font-medium uppercase tracking-wide text-ink-faint">
                      External Source Links
                    </h3>
                    <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap text-xs text-ink-dim">
                      {b.sources || "—"}
                    </pre>
                    {b.secondary_keywords ? (
                      <p className="mt-2 text-xs text-ink-faint">
                        secondary: <span className="font-mono">{b.secondary_keywords}</span>
                      </p>
                    ) : null}
                  </div>
                </div>
              </div>
            </PersistedDetails>
          ))}
        </div>
      )}
    </div>
  );
}
