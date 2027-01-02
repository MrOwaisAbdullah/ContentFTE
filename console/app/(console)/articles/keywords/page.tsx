import { Suspense } from "react";
import Link from "next/link";
import { Lightbulb } from "lucide-react";
import { engineView, engine, engineCached, type QueueView, type SiteList } from "@/lib/engine";
import { ErrorState } from "@/components/error-state";
import { PlanHeader } from "@/components/plan-header";
import { KeywordsSkeleton } from "@/components/skeletons";
import { currentInstance } from "@/lib/instances";
import { currentUser } from "@/lib/session";
import { TOPIC_ORDER, topicStatus } from "@/lib/topic-status";
import { Alert, Empty } from "@/lib/ui";
import { roleAllows } from "@/lib/users";
import { AddTopics } from "./add-topics";
import { TopicIdeasPanel } from "./topic-ideas";
import { TopicsTable } from "./topics-table";

export const dynamic = "force-dynamic";

const LIMIT = 200;

export default async function KeywordsPage({
  searchParams,
}: {
  // ?ok= / ?err= / ?deleted= are shown by the layout's FlashToaster.
  searchParams: Promise<{ status?: string; site?: string }>;
}) {
  const { status = "", site = "" } = await searchParams;
  return (
    <Suspense key={`${status}:${site}`} fallback={<KeywordsSkeleton />}>
      <KeywordsContent status={status} site={site} />
    </Suspense>
  );
}

function hrefFor(site: string, status = ""): string {
  const qs = new URLSearchParams({ site, ...(status ? { status } : {}) });
  return `/articles/keywords?${qs}`;
}

async function KeywordsContent({ status, site }: { status: string; site: string }) {
  let slug = site;
  let error = "";
  let sites: SiteList = { sites: [], count: 0 };
  let queue: QueueView | null = null;
  const [user, instance] = await Promise.all([currentUser(), currentInstance()]);

  try {
    sites = await engineCached<SiteList>("/sites", 5_000);
    if (!slug && sites.sites.length === 1) slug = sites.sites[0].slug;
    if (slug) {
      const qs = new URLSearchParams({ limit: String(LIMIT) });
      if (status) qs.set("status", status);
      queue = await engineView<QueueView>(`/sites/${encodeURIComponent(slug)}/queue?${qs}`);
    }
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  const canEdit = !!user && roleAllows(user.role, "reviewer");
  const counts = queue?.counts ?? {};
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const statuses = Object.keys(counts).sort((a, b) => TOPIC_ORDER.indexOf(a) - TOPIC_ORDER.indexOf(b));
  // The best topics first and the rejected ones last; the engine sends the newest first.
  const rows = [...(queue?.queue ?? [])].sort(
    (a, b) => Number(a.status === "retired") - Number(b.status === "retired") || (b.priority_score || 0) - (a.priority_score || 0) || b.id - a.id,
  );
  const shown = status ? (counts[status] ?? 0) : total;

  return (
    <div className="w-full min-w-0 max-w-full space-y-6">
      {error ? <ErrorState message={error} /> : null}

      <PlanHeader
        current="keywords"
        title="Keywords"
        sub="The topics this site writes about, best first. Approve the ones you want; the rest is never written."
        site={slug}
        runs={
          total
            ? [{ stage: "research", label: "Next: research these keywords", confirm: "Looks into the next keywords on this site's list. It uses AI credits.", from: "research", primary: true }]
            : []
        }
      />

      {!slug && sites.sites.length > 1 ? (
        <div className="space-y-4 rounded-xl border border-dashed border-line bg-card/40 p-6 sm:p-8">
          <h2 className="font-headline text-[15px] font-semibold text-ink">Choose a site to see its keywords</h2>
          <div className="flex flex-wrap gap-2">
            {sites.sites.map((s) => (
              <Link
                key={s.slug}
                href={hrefFor(s.slug)}
                scroll={false}
                className="touch-h inline-flex items-center rounded-lg border border-line bg-surface-container px-3 py-1.5 text-[12px] text-ink transition-colors hover:border-accent hover:text-accent"
              >
                {s.name || s.slug}
              </Link>
            ))}
          </div>
        </div>
      ) : null}

      {slug && queue ? (
        <>
          {canEdit ? (
            <>
              <AddTopics site={slug} instance={instance.name} />
              <TopicIdeasPanel key={`ideas-${slug}`} site={slug} instance={instance.name} />
            </>
          ) : null}
          <div className="space-y-4">
            {total ? (
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                {["", ...statuses].map((st) => (
                  <Link
                    key={st || "all"}
                    href={hrefFor(slug, st)}
                    scroll={false}
                    aria-current={status === st ? "page" : undefined}
                    className={`touch-h inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-medium transition-colors ${
                      status === st ? "border-accent bg-accent text-white" : "border-line bg-card text-ink-dim hover:border-ink-faint hover:text-ink"
                    }`}
                  >
                    {st ? topicStatus(st) : "All"}
                    <span className={`text-[10px] ${status === st ? "text-white/80" : "text-ink-faint"}`}>{st ? counts[st] : total}</span>
                  </Link>
                ))}
                <a
                  href={`data:text/json;charset=utf-8,${encodeURIComponent(JSON.stringify(rows, null, 2))}`}
                  download={`keywords-${slug}.json`}
                  className="touch-h ml-auto inline-flex items-center text-accent hover:underline"
                >
                  Download list
                </a>
              </div>
            ) : null}
            {shown > rows.length ? <Alert>Showing the newest {rows.length} of {shown} topics.</Alert> : null}
            <TopicsTable
              key={slug}
              rows={rows}
              site={slug}
              instance={instance.name}
              canEdit={canEdit}
              canDelete={!!user && roleAllows(user.role, "owner")}
              empty={
                <Empty
                  icon={Lightbulb}
                  title={status ? `No topics under ${topicStatus(status)}` : "No topics yet"}
                  hint={status ? "Choose another filter above." : "Add a few above, in the words your customers use. Then press Research."}
                />
              }
            />
          </div>
        </>
      ) : null}
    </div>
  );
}
