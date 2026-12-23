import Link from "next/link";
import { notFound } from "next/navigation";
import {
  engine,
  engineCached,
  type EngineList,
  type SiteHealth,
  type SiteKeysView,
  type SiteList,
  type SiteSetup,
  type SpendSummary,
} from "@/lib/engine";
import { requireSession } from "@/lib/session";
import { Alert, PageHeader } from "@/lib/ui";
import { ArrowLeft } from "lucide-react";
import { SiteCadenceSettings } from "../site-cadence-settings";
import { SiteKeys } from "../site-keys";
import { defaultTab, parseTab } from "../settings-tabs";

export const dynamic = "force-dynamic";

export default async function SiteSettingsPage({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<{ tab?: string }>;
}) {
  await requireSession();
  const { slug } = await params;
  const { tab } = await searchParams;
  const enc = encodeURIComponent(slug);

  let sites: SiteList | null = null;
  let loadErr = "";
  try {
    sites = await engineCached<SiteList>("/sites", 5_000);
  } catch (e) {
    loadErr = e instanceof Error ? e.message : String(e);
  }

  const back = (
    <Link href={`/sites/${enc}`} className="touch-h inline-flex items-center gap-1 text-xs text-accent hover:underline">
      <ArrowLeft className="h-3 w-3" aria-hidden /> Back to the site
    </Link>
  );

  if (loadErr) {
    return (
      <div className="space-y-6">
        <PageHeader title="Settings" />
        <Alert tone="warn">Could not load sites: {loadErr}</Alert>
        {back}
      </div>
    );
  }

  const site = sites?.sites.find((s) => s.slug === slug);
  if (!site) notFound();

  const [setup, health, keysView, spend, engineList] = await Promise.all([
    engine<SiteSetup>(`/sites/${enc}/setup`).catch(() => null),
    engine<SiteHealth>(`/sites/${enc}/health`).catch(() => null),
    engine<SiteKeysView>(`/sites/${enc}/keys`).catch(() => null),
    engine<SpendSummary>(`/spend/summary?site_slug=${enc}`).catch(() => null),
    engineCached<EngineList>("/engines", 10_000).catch(() => null),
  ]);

  const connected =
    setup?.steps.find((s) => s.key === "connect")?.done ??
    Boolean((site.secrets_set as Record<string, boolean> | undefined)?.wp_app_password);

  return (
    <div className="space-y-6">
      {back}
      <PageHeader title={`Settings: ${site.name || site.slug}`} sub="One Save button saves every tab except API keys." />
      {/* Remounts after a save that changed something, so fields show what is stored and typed secrets are cleared. */}
      <SiteCadenceSettings
        key={JSON.stringify([site.settings, site.secrets_set])}
        site={site}
        initialTab={parseTab(tab) ?? defaultTab(site.site_type, connected)}
        setup={setup}
        cadence={health?.cadence}
        spend={spend}
        engines={engineList?.engines ?? []}
        keysPanel={
          keysView ? (
            <SiteKeys slug={slug} keys={keysView.keys} />
          ) : (
            <Alert tone="warn">API keys could not be loaded. Reload the page to try again.</Alert>
          )
        }
      />
    </div>
  );
}
