// Shared top of Keywords, Research and Briefs: which planning step this is, and what to run to fill it.
import { engine, type StagesView } from "@/lib/engine";
import { PLAN_STEPS, type PlanKey } from "@/lib/article-steps";
import { BTN_GHOST, BTN_PRIMARY, PageHeader, fmtAgo } from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";
import { StepRail } from "@/components/step-rail";
import { runStageAction } from "@/actions/stages";
import { withSite } from "@/lib/site-memory";

export interface PlanRun {
  stage: "research" | "brief" | "content";
  label: string;
  confirm: string;
  /** The page to open after the run starts; the logs when left out. */
  from: "research" | "briefs";
  primary?: boolean;
}

export async function PlanHeader({
  current,
  title,
  sub,
  site,
  runs,
}: {
  current: PlanKey;
  title: string;
  sub: string;
  site: string;
  runs: PlanRun[];
}) {
  const stages = site ? await engine<StagesView>("/stages?limit=200").catch(() => null) : null;
  return (
    <div className="space-y-5">
      <StepRail
        label="Planning steps"
        current={current}
        steps={PLAN_STEPS.map((s) => ({ key: s.key, label: s.label, href: withSite(s.href, site) }))}
      />
      <PageHeader title={title} sub={sub} />
      {site ? (
        <div className="flex flex-wrap items-center gap-3">
          {runs.map((r) => {
            const running = stages?.running?.includes(r.stage) ?? false;
            const last = stages?.last?.[r.stage];
            return (
              <form key={r.stage} action={runStageAction} className="flex flex-wrap items-center gap-2">
                <input type="hidden" name="stage" value={r.stage} />
                <input type="hidden" name="site" value={site} />
                <input type="hidden" name="from" value={r.from} />
                <PendingButton
                  pendingLabel="Starting…"
                  disabled={running}
                  confirmTitle={r.label}
                  confirmMessage={r.confirm}
                  confirmButtonLabel="Start"
                  confirmVariant="primary"
                  className={`touch-h px-4 text-sm ${r.primary ? BTN_PRIMARY : BTN_GHOST}`}
                >
                  {running ? "Running now…" : r.label}
                </PendingButton>
                {!running && last && !last.ok ? (
                  <span className="text-xs text-danger">Last run failed {fmtAgo(last.finished_at)}. See Logs for the reason.</span>
                ) : null}
              </form>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
