import { engine, type EngineList, type PlatformSettingsView } from "@/lib/engine";
import { requireSession } from "@/lib/session";
import { Alert, PageHeader } from "@/lib/ui";
import { SharedServicesForm } from "./engine-settings-form";
import { EnginesManager } from "./engines-manager";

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
  try {
    [engines, services] = await Promise.all([
      engine<EngineList>("/engines"),
      engine<PlatformSettingsView>("/platform/settings"),
    ]);
  } catch (e) {
    loadErr = e instanceof Error ? e.message : String(e);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Engine settings"
        sub="Create engines here, each with its own kind, keys and limits, then assign sites to them. Everything is saved here; nothing to edit on the server."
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
      {engines ? <EnginesManager engines={engines.engines} encrypted={engines.encrypted} canEdit={canEdit} /> : null}
      {services ? <SharedServicesForm view={services} canEdit={canEdit} /> : null}
    </div>
  );
}
