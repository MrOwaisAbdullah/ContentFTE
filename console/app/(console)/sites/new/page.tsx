import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { engineCached, type EngineList } from "@/lib/engine";
import { requireRole } from "@/lib/guard";
import { PageHeader } from "@/lib/ui";
import { NewSiteForm } from "./new-site-form";

export const dynamic = "force-dynamic";

export default async function NewSitePage() {
  await requireRole("owner", "/sites");
  const engines = await engineCached<EngineList>("/engines", 10_000).catch(() => null);
  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <Link href="/sites" className="touch-h inline-flex items-center gap-1 text-xs text-accent hover:underline">
        <ArrowLeft className="h-3 w-3" aria-hidden /> All sites
      </Link>
      <PageHeader
        title="Add a site"
        sub="Start with the name and address. We then take you through the rest, one step at a time."
      />
      <NewSiteForm engines={(engines?.engines ?? []).map((e) => ({ slug: e.slug, name: e.name }))} />
    </div>
  );
}
