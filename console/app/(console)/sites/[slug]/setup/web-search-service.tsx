// Web search, connected without leaving the setup. The key belongs to the engine, so every site uses it.
import { CircleCheck } from "lucide-react";
import { saveEngineSettingsAction } from "@/actions/instances";
import { HowTo, WebSearchGuide } from "@/components/guides";
import { PendingButton } from "@/lib/interactive";
import { BTN_PRIMARY } from "@/lib/ui";

const input =
  "touch-h w-full rounded-lg border border-line bg-card px-3 py-2 font-mono text-xs text-ink focus:border-accent focus:outline-none";

export function WebSearchService({ connected, slug }: { connected: boolean; slug: string }) {
  if (connected) {
    return (
      <p className="flex items-center gap-2 rounded-xl border border-line bg-card px-4 py-3 text-sm text-ink">
        <CircleCheck className="h-4 w-4 shrink-0 text-emerald-500" aria-hidden />
        Web search is connected.
      </p>
    );
  }
  return (
    <section aria-labelledby="web-search-service" className="space-y-4 rounded-xl border border-accent/50 bg-card p-5 sm:p-6">
      <div>
        <h2 id="web-search-service" className="text-base font-semibold text-ink">Add your Tavily key</h2>
        <p className="mt-0.5 text-sm leading-6 text-ink-dim">You do this once for all your sites. The free plan is enough to start.</p>
      </div>
      <HowTo title="How to get the key" open>
        <WebSearchGuide />
      </HowTo>
      <form action={saveEngineSettingsAction} className="space-y-4">
        <input type="hidden" name="setup_slug" value={slug} />
        <input type="hidden" name="setup_step" value="search" />
        <div className="space-y-1.5">
          <label htmlFor="TAVILY_API_KEY" className="block text-xs font-semibold text-ink">Tavily key</label>
          <input id="TAVILY_API_KEY" name="TAVILY_API_KEY" type="password" autoComplete="off" required className={input} />
        </div>
        <div className="flex justify-end">
          <PendingButton pendingLabel="Saving…" className={`touch-h ${BTN_PRIMARY} justify-center`}>Connect web search</PendingButton>
        </div>
      </form>
    </section>
  );
}
