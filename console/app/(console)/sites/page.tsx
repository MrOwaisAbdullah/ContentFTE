import { Suspense } from "react";
import {
  engine,
  engineCached,
  type EngineList,
  type SearchConsoleView,
  type SiteHealth,
  type SiteList,
  type SiteSetup,
} from "@/lib/engine";
import { currentInstance } from "@/lib/instances";
import { requireSession } from "@/lib/session";
import { BTN_GHOST, BTN_PRIMARY, PageHeader } from "@/lib/ui";
import { Freshness } from "@/components/freshness";
import { ErrorState } from "@/components/error-state";
import { SitesSkeleton } from "@/components/skeletons";
import { Glyph } from "@/components/glyph";
import { SitesFleetClient } from "./sites-client";
import { setupSummary } from "./[slug]/setup-steps";

export const dynamic = "force-dynamic";

export default async function SitesPage() {
  await requireSession();
  return (
    <Suspense fallback={<SitesSkeleton />}>
      <SitesContent />
    </Suspense>
  );
}

async function SitesContent() {
  await currentInstance();

  // Independent engine calls run together; slow-changing ones use the short TTL cache.
  const [engineList, sitesSettled, sc] = await Promise.all([
    engineCached<EngineList>("/engines", 10_000).catch(() => null),
    engineCached<SiteList>("/sites", 5_000)
      .then((value) => ({ value, error: null as string | null }))
      .catch((e) => ({ value: null as SiteList | null, error: e instanceof Error ? e.message : String(e) })),
    engineCached<SearchConsoleView>("/search-console", 30_000).catch(() => null),
  ]);
  const sites = sitesSettled.value;
  const loadErr = sitesSettled.error;

  /* Health and setup per site, all in parallel; a failure only blanks that cell. */
  const [health, setups] = await Promise.all([
    Promise.all(
      (sites?.sites ?? []).map((s) =>
        engine<SiteHealth>(`/sites/${encodeURIComponent(s.slug)}/health`).catch(() => null),
      ),
    ),
    Promise.all(
      (sites?.sites ?? []).map((s) =>
        engine<SiteSetup>(`/sites/${encodeURIComponent(s.slug)}/setup`, { timeoutMs: 5_000 })
          .then((setup) => setupSummary(setup, s.slug))
          .catch(() => null),
      ),
    ),
  ]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Sites"
        sub="Your websites. Open a site to see what to do next."
        meta={<Freshness at={new Date().toISOString()} ok={sites !== null} />}
        right={
          <>
            <a
              href={`data:text/json;charset=utf-8,${encodeURIComponent(JSON.stringify(sites?.sites ?? [], null, 2))}`}
              download="sites.json"
              className={`touch-h ${BTN_GHOST}`}
            >
              <Glyph name="file_download" className="text-[16px]" />
              Download site list
            </a>
            <a href="#provision-form" className={`touch-h ${BTN_PRIMARY}`}>
              <Glyph name="add" className="text-[16px]" />
              Add a site
            </a>
          </>
        }
      />

      {loadErr ? <ErrorState message={loadErr} /> : null}

      <SitesFleetClient
        sites={sites?.sites ?? []}
        health={health}
        setups={setups}
        sc={sc}
        engines={(engineList?.engines ?? []).map((e) => ({ slug: e.slug, name: e.name }))}
      />
    </div>
  );
}
