// "Run a step by hand" on the Logs page. Normal work never needs it: each step has its button on its own page.
import { runStageAction } from "@/actions/stages";
import { engine, engineCached, type SiteList, type StagesView } from "@/lib/engine";
import { nameOf, siteNames } from "@/lib/site-names";
import { PendingButton } from "@/lib/interactive";
import { BTN_GHOST, fmtAgo } from "@/lib/ui";

const RUNS: { stage: string; title: string; what: string; cost: string }[] = [
  { stage: "research", title: "Research keywords", what: "Looks into the next keywords on the list.", cost: "It uses AI credits." },
  { stage: "brief", title: "Write a brief", what: "Turns the next research finding into a brief.", cost: "It uses AI credits." },
  { stage: "content", title: "Write an article", what: "Writes the next brief that has no article yet.", cost: "It uses AI and picture credits." },
  { stage: "post", title: "Publish the next article", what: "Sends the next approved article to its site.", cost: "It changes the live site." },
  { stage: "discover_topics", title: "Find new topics", what: "Looks for new topic ideas.", cost: "It uses AI credits." },
  { stage: "mine_feedback", title: "Keywords from feedback", what: "Turns review comments into new keywords.", cost: "It uses AI credits." },
  { stage: "freshness_sweep", title: "Check old posts", what: "Checks published posts for outdated facts.", cost: "It can change the live site." },
  { stage: "decay", title: "Refresh falling posts", what: "Updates posts that are losing visitors.", cost: "It can change the live site." },
  { stage: "repurpose", title: "Make social versions", what: "Prepares shorter versions of published posts.", cost: "It uses AI credits." },
  { stage: "search_performance_review", title: "Review search results", what: "Records how posts are doing in search.", cost: "It uses AI credits." },
  { stage: "serp_drift", title: "Check ranking changes", what: "Compares search results with the last check.", cost: "It changes nothing on the site." },
  { stage: "log_coverage", title: "Check review records", what: "Counts how many posts were approved or sent back.", cost: "It changes nothing on the site." },
];

export async function ManualRuns({ site }: { site: string }) {
  const [view, sites] = await Promise.all([
    engine<StagesView>("/stages?limit=200").catch(() => null),
    site ? engineCached<SiteList>("/sites", 5_000).catch(() => null) : null,
  ]);
  const siteName = nameOf(siteNames(sites?.sites ?? []), site);
  return (
    <details className="rounded-xl border border-line bg-card">
      <summary className="touch-h flex cursor-pointer items-center px-4 py-3 text-sm font-medium text-ink">
        Run a step by hand
        <span className="ml-2 text-xs font-normal text-ink-faint">{site ? `for ${siteName}` : "for the default site; choose a site at the top to change it"}</span>
      </summary>
      <ul className="grid gap-px border-t border-line/60 sm:grid-cols-2">
        {RUNS.map((r) => {
          const running = view?.running?.includes(r.stage) ?? false;
          const last = view?.last?.[r.stage];
          return (
            <li key={r.stage} className="flex items-center justify-between gap-3 px-4 py-3">
              <div className="min-w-0">
                <p className="text-sm font-medium text-ink">{r.title}</p>
                <p className="text-xs text-ink-faint">{r.what}</p>
                {last ? (
                  <p className={`text-xs ${last.ok ? "text-ink-faint" : "text-danger"}`} title={last.detail || undefined}>
                    Last run {last.ok ? "worked" : "failed"} {fmtAgo(last.finished_at)}
                  </p>
                ) : null}
              </div>
              <form action={runStageAction} className="shrink-0">
                <input type="hidden" name="stage" value={r.stage} />
                {site ? <input type="hidden" name="site" value={site} /> : null}
                <PendingButton
                  pendingLabel="Starting…"
                  disabled={running}
                  confirmTitle={r.title}
                  confirmMessage={`${r.what} ${r.cost}`}
                  confirmButtonLabel="Start"
                  className={`touch-h ${BTN_GHOST}`}
                  aria-label={`Run: ${r.title}`}
                >
                  {running ? "Running…" : "Run"}
                </PendingButton>
              </form>
            </li>
          );
        })}
      </ul>
    </details>
  );
}
