import { engine, engineCached, type EngineList, type PlatformSettingsView, type SearchConsoleView } from "@/lib/engine";
import { requireSession } from "@/lib/session";
import { Alert, PageHeader } from "@/lib/ui";
import { SharedServicesForm } from "./engine-settings-form";
import { EnginesManager } from "./engines-manager";
import { SearchConsoleForm } from "./search-console-form";

export const dynamic = "force-dynamic";

export default async function EngineSettingsPage({
  searchParams,
}: {
  searchParams?: Promise<{ ok?: string; err?: string }>;
}) {
  const user = await requireSession();
  const sp = searchParams ? await searchParams : {};
  const canEdit = user.role === "owner";
  let engines: EngineList | null = null;
  let services: PlatformSettingsView | null = null;
  let loadErr = "";
  let googleEmail = "";
  try {
    const [engineList, shared, search] = await Promise.all([
      engine<EngineList>("/engines"),
      engine<PlatformSettingsView>("/platform/settings"),
      // Only for the address to share the sites with; a failure here hides nothing else.
      engineCached<SearchConsoleView>("/search-console", 30_000).catch(() => null),
    ]);
    engines = engineList;
    services = shared;
    googleEmail = search?.service_account_email ?? "";
  } catch (e) {
    loadErr = e instanceof Error ? e.message : String(e);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="AI & engine"
        sub="The keys your sites share, and optional engines that give a group of sites its own keys and limits. Everything is saved here; nothing to edit on the server."
      />
      {sp?.ok ? <Alert tone="success">{sp.ok}</Alert> : null}
      {sp?.err ? <Alert tone="error">{sp.err}</Alert> : null}
      {loadErr ? (
        <Alert tone="warn">
          Could not load the engines: {loadErr}. If the engine was just updated, restart it once so it creates the new
          tables.
        </Alert>
      ) : null}
      {!canEdit ? <p className="text-xs text-ink-faint">Only an owner can change these. You can read them.</p> : null}
      {services ? <SharedServicesForm view={services} canEdit={canEdit} /> : null}
      {services ? (
        <SearchConsoleForm
          source={services.fields.SEARCH_CONSOLE_CREDENTIALS?.source ?? "unset"}
          email={googleEmail}
          canEdit={canEdit}
        />
      ) : null}
      {engines ? <EnginesManager engines={engines.engines} encrypted={engines.encrypted} canEdit={canEdit} /> : null}
    </div>
  );
}
