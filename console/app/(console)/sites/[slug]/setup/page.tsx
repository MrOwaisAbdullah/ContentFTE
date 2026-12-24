// Guided setup of one site: the settings, one step at a time, ending with the first article.
import { Suspense } from "react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowRight, CircleAlert, CircleCheck, Minus } from "lucide-react";
import { engine, engineCached, type EngineList, type SiteKeysView, type SiteList, type SiteSetup } from "@/lib/engine";
import { requireRole } from "@/lib/guard";
import { Alert, BTN_GHOST, BTN_PRIMARY, PageHeader } from "@/lib/ui";
import ConsoleLoading from "../../../loading";
import { HowTo } from "@/components/guides";
import { StepRail } from "@/components/step-rail";
import { SiteCadenceSettings } from "../site-cadence-settings";
import { SiteKeys } from "../site-keys";
import { PictureService } from "./picture-service";
import { WebSearchService } from "./web-search-service";
import { SETUP_TAB, parseStep, setupStepHref, setupView, type StepKey } from "../setup-steps";

export const dynamic = "force-dynamic";

const SKIPPED: Partial<Record<StepKey, string>> = {
  search: "No web search, so posts have no outside sources",
  voice: "Skipped, the standard writing style is used",
  images: "Skipped, the standard look is used",
};

export default async function SiteSetupPage({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<{ step?: string }>;
}) {
  const { slug } = await params;
  const enc = encodeURIComponent(slug);
  await requireRole("owner", `/sites/${enc}`);
  const { step = "" } = await searchParams;
  // Keyed by step: without its own boundary, a step change could wait for good with the old step on screen.
  return (
    <Suspense key={`${slug}:${step}`} fallback={<ConsoleLoading />}>
      <SetupContent slug={slug} step={step} />
    </Suspense>
  );
}

async function SetupContent({ slug, step }: { slug: string; step: string }) {
  const enc = encodeURIComponent(slug);

  const [sites, setup, engineList] = await Promise.all([
    engineCached<SiteList>("/sites", 5_000).catch((e: unknown) => (e instanceof Error ? e.message : String(e))),
    engine<SiteSetup>(`/sites/${enc}/setup`).catch(() => null),
    engineCached<EngineList>("/engines", 10_000).catch(() => null),
  ]);
  const site = typeof sites === "string" ? null : sites.sites.find((s) => s.slug === slug);
  if (typeof sites !== "string" && !site) notFound();
  if (typeof sites === "string" || !site || !setup) {
    return (
      <div className="space-y-6">
        <PageHeader title="Set up your site" />
        <Alert tone="warn">The setup could not be loaded. Reload the page to try again.</Alert>
      </div>
    );
  }

  const { items } = setupView(setup, slug);
  const noPictures = Boolean(setup.pictures && !setup.pictures.ai && !setup.pictures.stock);
  const current = parseStep(step, items) ?? items.find((i) => i.state === "next") ?? items[items.length - 1];
  const at = items.indexOf(current);
  const next = items[at + 1];
  const previous = items[at - 1];
  const tab = SETUP_TAB[current.key];
  const connectByKey = current.key === "connect" && setup.site_type !== "wordpress";
  const keys = connectByKey ? await engine<SiteKeysView>(`/sites/${enc}/keys`).catch(() => null) : null;
  const missing = items.filter((i) => i.required && i.state !== "done" && i.key !== "first_article");

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-medium text-ink-dim">Setting up {site.name || site.slug}</span>
        <Link href={`/sites/${enc}`} className="touch-h inline-flex items-center text-accent hover:underline">
          Finish later
        </Link>
      </div>
      <StepRail
        label="Setup steps"
        current={current.key}
        steps={items.map((i) => ({
          key: i.key,
          label: i.short,
          done: i.state === "done",
          href: setupStepHref(slug, i.key),
        }))}
      />
      <PageHeader title={current.title} sub={current.why} />

      {current.key === "images" ? <PictureService pictures={setup.pictures} slug={slug} /> : null}

      {current.key === "search" ? (
        <>
          <WebSearchService connected={current.state === "done"} slug={slug} />
          <div className="flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
            <Link href={setupStepHref(slug, previous.key)} className={`touch-h ${BTN_GHOST} justify-center`}>
              Back
            </Link>
            <Link
              href={setupStepHref(slug, next.key)}
              className={`touch-h ${current.state === "done" ? BTN_PRIMARY : BTN_GHOST} justify-center`}
            >
              {current.state === "done" ? "Continue" : "Skip for now"} <ArrowRight className="h-4 w-4" aria-hidden />
            </Link>
          </div>
        </>
      ) : tab ? (
        <SiteCadenceSettings
          key={JSON.stringify([current.key, site.settings, site.secrets_set])}
          site={site}
          initialTab={tab}
          setup={setup}
          engines={engineList?.engines ?? []}
          keysPanel={null}
          wizard={{
            step: current.key,
            next: next.key,
            backHref: previous ? setupStepHref(slug, previous.key) : undefined,
            skipHref: setupStepHref(slug, next.key),
            optional: !current.required,
          }}
        />
      ) : (
        <div className="space-y-5 rounded-xl border border-line bg-card p-5 sm:p-6">
          <ul className="space-y-2">
            {items.slice(0, -1).map((i) => (
              <li key={i.key} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-line px-3 py-2.5 text-sm">
                {i.state === "done" ? (
                  <CircleCheck className="h-4 w-4 shrink-0 text-emerald-500" aria-hidden />
                ) : i.required ? (
                  <CircleAlert className="h-4 w-4 shrink-0 text-gold" aria-hidden />
                ) : (
                  <Minus className="h-4 w-4 shrink-0 text-ink-faint" aria-hidden />
                )}
                <span className="font-medium text-ink">{i.short}</span>
                <span className="text-xs text-ink-faint">
                  {i.state === "done" ? "Ready" : i.required ? "Still needed" : i.key === "images" && noPictures ? "No picture service yet, so posts get no pictures" : (SKIPPED[i.key] ?? "Not set yet")}
                </span>
                <Link href={setupStepHref(slug, i.key)} className="touch-h ml-auto inline-flex items-center text-xs text-accent hover:underline">
                  {i.state === "done" ? "Change" : "Set it up"}
                  <span className="sr-only">: {i.title}</span>
                </Link>
              </li>
            ))}
          </ul>
          {missing.length ? (
            <Alert tone="warn">
              {missing.some((m) => m.key === "ai")
                ? "Add an AI key before you write: without one, no article can be written."
                : "You can write now. Connect the site before you publish."}
            </Alert>
          ) : null}
          <div className="flex flex-col gap-3 border-t border-line/60 pt-5 sm:flex-row sm:items-center sm:justify-between">
            <Link href={`/sites/${enc}`} className={`touch-h ${BTN_GHOST} justify-center`}>
              Go to the site page
            </Link>
            {missing.some((m) => m.key === "ai") ? (
              <Link href={setupStepHref(slug, "ai")} className={`touch-h ${BTN_PRIMARY} justify-center px-5 py-2.5 text-sm`}>
                Add an AI key <ArrowRight className="h-4 w-4" aria-hidden />
              </Link>
            ) : (
              <Link href={`/articles/new?site=${enc}`} className={`touch-h ${BTN_PRIMARY} justify-center px-5 py-2.5 text-sm`}>
                Write the first article <ArrowRight className="h-4 w-4" aria-hidden />
              </Link>
            )}
          </div>
        </div>
      )}

      {connectByKey ? (
        <HowTo title="Or let your website fetch the posts with an API key">
          <div className="space-y-4">
            <p className="text-sm leading-6 text-ink-dim">
              Only for an engine with a public web address. Ask whoever hosts ContentFTE before you choose this.
            </p>
            {keys ? (
              <SiteKeys slug={slug} keys={keys.keys} />
            ) : (
              <Alert tone="warn">API keys could not be loaded. Reload the page to try again.</Alert>
            )}
          </div>
        </HowTo>
      ) : null}
    </div>
  );
}
