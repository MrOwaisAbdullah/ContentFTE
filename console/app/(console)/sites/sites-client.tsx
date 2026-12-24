"use client";

import { useState, useTransition } from "react";
import Link from "next/link";
import { deleteSiteAction } from "@/actions/instances";
import { PendingButton } from "@/lib/interactive";
import type { SearchConsoleView, SiteHealth, SiteList } from "@/lib/engine";
import { Glyph } from "@/components/glyph";
import { automationLabel, automationOf } from "@/lib/automation";

type SiteItem = SiteList["sites"][number];

export function SitesFleetClient({
  sites,
  health,
  setups,
  sc,
}: {
  sites: SiteItem[];
  health: (SiteHealth | null)[];
  setups: ({ finished: boolean; text: string } | null)[];
  sc: SearchConsoleView | null;
}) {
  const [filter, setFilter] = useState<"all" | "wp" | "custom" | "auto" | "draft">("all");
  const [, startFilterTransition] = useTransition();
  const setSiteFilter = (next: typeof filter) =>
    startFilterTransition(() => setFilter(next));

  const wpCount = sites.filter((s) => s.site_type === "wordpress").length;
  const customCount = sites.filter((s) => s.site_type !== "wordpress").length;
  const isAutopilot = (s: SiteItem) => automationOf(s.settings as Record<string, unknown>) === "autopilot";
  const autoCount = sites.filter(isAutopilot).length;
  const draftCount = sites.length - autoCount;

  const filteredSites = sites.filter((s) => {
    if (filter === "wp") return s.site_type === "wordpress";
    if (filter === "custom") return s.site_type !== "wordpress";
    if (filter === "auto") return isAutopilot(s);
    if (filter === "draft") return !isAutopilot(s);
    return true;
  });

  return (
    <div>
        <div>
          <div className="rounded-xl bg-surface-lowest border border-outline-variant/30 space-y-5 shadow-xs p-4 sm:p-6">
            {/* Table Header & Filter Pills */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-outline-variant/20">
              <div>
                <h2 className="font-headline text-[15px] text-ink font-semibold flex items-center gap-2">
                  <span>Your sites</span>
                </h2>
                <p className="text-[12px] text-secondary">
                  Open a site to finish its setup or change its settings.
                </p>
              </div>

              {/* Filter Pills */}
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setSiteFilter("all")}
                  aria-pressed={filter === "all"}
                  className={`touch-h px-2.5 py-1 rounded text-[11px] font-mono transition-all ${
                    filter === "all"
                      ? "bg-primary-container text-white font-semibold shadow-xs"
                      : "bg-surface-container text-secondary hover:text-ink border border-outline-variant/20"
                  }`}
                >
                  All ({sites.length})
                </button>
                <button
                  type="button"
                  onClick={() => setSiteFilter("wp")}
                  aria-pressed={filter === "wp"}
                  className={`touch-h px-2.5 py-1 rounded text-[11px] font-mono transition-all ${
                    filter === "wp"
                      ? "bg-primary-container text-white font-semibold shadow-xs"
                      : "bg-surface-container text-secondary hover:text-ink border border-outline-variant/20"
                  }`}
                >
                  WordPress ({wpCount})
                </button>
                <button
                  type="button"
                  onClick={() => setSiteFilter("custom")}
                  aria-pressed={filter === "custom"}
                  className={`touch-h px-2.5 py-1 rounded text-[11px] font-mono transition-all ${
                    filter === "custom"
                      ? "bg-primary-container text-white font-semibold shadow-xs"
                      : "bg-surface-container text-secondary hover:text-ink border border-outline-variant/20"
                  }`}
                >
                  Other ({customCount})
                </button>
                <button
                  type="button"
                  onClick={() => setSiteFilter("auto")}
                  aria-pressed={filter === "auto"}
                  className={`touch-h px-2.5 py-1 rounded text-[11px] font-mono transition-all ${
                    filter === "auto"
                      ? "bg-primary-container text-white font-semibold shadow-xs"
                      : "bg-surface-container text-secondary hover:text-ink border border-outline-variant/20"
                  }`}
                >
                  Autopilot ({autoCount})
                </button>
                <button
                  type="button"
                  onClick={() => setSiteFilter("draft")}
                  aria-pressed={filter === "draft"}
                  className={`touch-h px-2.5 py-1 rounded text-[11px] font-mono transition-all ${
                    filter === "draft"
                      ? "bg-primary-container text-white font-semibold shadow-xs"
                      : "bg-surface-container text-secondary hover:text-ink border border-outline-variant/20"
                  }`}
                >
                  Not on autopilot ({draftCount})
                </button>
              </div>
            </div>

            {/* Table Container */}
            <div className="stack-table overflow-x-auto">
              <table className="w-full text-left border-collapse sm:min-w-[760px]">
                <thead>
                  <tr className="border-b border-outline-variant/30 text-secondary text-[11px] font-mono uppercase tracking-wider">
                    <th className="py-3 px-3 whitespace-nowrap">Site</th>
                    <th className="py-3 px-3 whitespace-nowrap">Setup</th>
                    <th className="py-3 px-3 whitespace-nowrap">Type</th>
                    <th className="py-3 px-3 whitespace-nowrap">Runs automatically</th>
                    <th className="py-3 px-3 whitespace-nowrap">Schedule</th>
                    <th className="py-3 px-3 whitespace-nowrap">Health</th>
                    <th className="py-3 px-3 text-right whitespace-nowrap">Search Console</th>
                    <th className="py-3 px-3 text-right whitespace-nowrap">ACTIONS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-outline-variant/15 text-[12px]">
                  {filteredSites.length > 0 ? (
                    filteredSites.map((s) => {
                      const idx = sites.findIndex((x) => x.slug === s.slug);
                      const h = health[idx];
                      const gscSite = sc?.sites?.find((x) => x.slug === s.slug);
                      const isAuto = isAutopilot(s);
                      const isWp = s.site_type === "wordpress";

                      const setup = setups[idx];
                      // A site that is not set up has nothing to be healthy about yet.
                      const unfinished = setup ? !setup.finished : false;
                      const isHealthy = !unfinished && h && h.critical.length === 0;

                      return (
                        <tr key={s.id} className="hover:bg-surface-container transition-colors group">
                          {/* Slug / Site */}
                          <td className="py-3.5 px-3">
                            <div className="flex items-center gap-2">
                              <span
                                className={`w-2 h-2 rounded-full shrink-0 ${
                                  isHealthy ? "bg-tertiary" : unfinished ? "bg-slate-400" : "bg-danger"
                                }`}
                              />
                              <div className="flex flex-col min-w-0">
                                <Link
                                  href={`/sites/${encodeURIComponent(s.slug)}`}
                                  className="touch-h inline-flex items-center text-[13px] font-semibold text-ink group-hover:text-primary-container transition-colors truncate"
                                >
                                  {s.name || s.slug}
                                </Link>
                                <span className="text-[11px] text-secondary truncate">
                                  {(s.base_url || "").replace(/^https?:\/\//, "").replace(/\/$/, "")}
                                </span>
                              </div>
                            </div>
                          </td>

                          <td className="py-3.5 px-3 text-[11px]">
                            {setup ? (
                              <Link
                                href={`/sites/${encodeURIComponent(s.slug)}${setup.finished ? "" : "/setup"}`}
                                className={`touch-h inline-flex items-center gap-1 ${setup.finished ? "text-tertiary" : "font-semibold text-primary-container underline"}`}
                              >
                                <Glyph name={setup.finished ? "check_circle" : "arrow_forward"} className="text-[14px]" />
                                {setup.text}
                              </Link>
                            ) : (
                              <span className="text-secondary">Unknown</span>
                            )}
                          </td>

                          {/* Architecture */}
                          <td className="py-3.5 px-3 max-sm:hidden">
                            <span className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-mono bg-surface-container border border-outline-variant/40 text-ink">
                              {isWp ? "WordPress" : "Other"}
                            </span>
                          </td>

                          {/* Mode */}
                          <td className="py-3.5 px-3">
                            {isAuto ? (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono bg-primary-container/15 text-primary-container border border-primary-container/30">
                                <Glyph name="bolt" className="text-[12px]" />
                                Autopilot
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono bg-surface-container text-secondary border border-outline-variant/30">
                                <Glyph name="edit_note" className="text-[12px]" />
                                {automationLabel(automationOf(s.settings as Record<string, unknown>))}
                              </span>
                            )}
                          </td>

                          {/* Cadence */}
                          <td className="py-3.5 px-3 max-sm:hidden">
                            {(() => {
                              const siteSettings = (s.settings || {}) as Record<string, any>;
                              // What the engine acts on; a site that never chose is daily.
                              const cadenceFreq = String(h?.cadence?.frequency || siteSettings.posting_frequency || "daily");
                              const freqMap: Record<string, string> = {
                                daily: "Daily",
                                every_2_days: "Every 2 days",
                                twice_a_week: "Twice a week",
                                weekly: "Weekly",
                                biweekly: "Bi-Weekly",
                                monthly: "Monthly",
                                manual: "Manual Only",
                              };
                              const off = automationOf(siteSettings) === "off";
                              const label = off ? "No schedule" : freqMap[cadenceFreq] || cadenceFreq;
                              return (
                                <div className="flex flex-col">
                                  <span className="font-mono text-[11px] font-semibold text-ink">
                                    {label}
                                  </span>
                                </div>
                              );
                            })()}
                          </td>

                          {/* Health Probe */}
                          <td className="py-3.5 px-3 max-sm:hidden">
                            <div className="flex items-center gap-1.5 font-mono text-[11px]">
                              <span
                                className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                                  isHealthy ? "bg-tertiary animate-pulse" : unfinished || !h ? "bg-slate-400" : "bg-danger"
                                }`}
                              />
                              <span className={isHealthy ? "text-tertiary" : unfinished || !h ? "text-secondary" : "text-danger"}>
                                {unfinished ? "Not set up" : !h ? "Unknown" : isHealthy ? "OK" : "Problems"}
                              </span>
                            </div>
                          </td>

                          {/* GSC Status */}
                          <td className="py-3.5 px-3 max-sm:hidden text-right">
                            {gscSite?.connected === true ? (
                              <div>
                                <span className="font-mono text-[11px] text-tertiary font-semibold">
                                  Connected
                                </span>
                                <span className="text-secondary block text-[10px]">
                                  {gscSite.metrics_28d
                                    ? `${gscSite.metrics_28d.impressions.toLocaleString("en-US")} views · ${gscSite.metrics_28d.clicks.toLocaleString("en-US")} clicks`
                                    : "Last 28 days"}
                                </span>
                              </div>
                            ) : (
                              <div>
                                <span className="font-mono text-[11px] text-secondary">Not connected</span>
                              </div>
                            )}
                          </td>

                          {/* Action Buttons */}
                          <td className="py-3.5 px-3 text-right">
                            <div className="flex items-center justify-end gap-1 opacity-80 group-hover:opacity-100 transition-opacity">
                              {s.base_url && (
                                <a
                                  href={s.base_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="touch-target inline-flex items-center justify-center p-1 text-secondary hover:text-ink rounded hover:bg-surface-container"
                                  title="Visit site"
                                  aria-label={`Visit ${s.name || s.slug}`}
                                >
                                  <Glyph name="open_in_new" className="text-[16px]" />
                                </a>
                              )}
                              <Link
                                href={`/sites/${encodeURIComponent(s.slug)}/settings`}
                                aria-label={`Settings for ${s.name || s.slug}`}
                                className="touch-target inline-flex items-center justify-center p-1 text-secondary hover:text-ink rounded hover:bg-surface-container"
                                title="Settings"
                              >
                                <Glyph name="settings" className="text-[16px]" />
                              </Link>
                              <form action={deleteSiteAction} className="inline-block">
                                <input type="hidden" name="slug" value={s.slug} />
                                <PendingButton
                                  confirmTitle="Delete site"
                                  confirmMessage={`Delete "${s.name || s.slug}"? Its articles and keywords are permanently deleted here.`}
                                  confirmButtonLabel="Delete site"
                                  confirmVariant="danger"
                                  pendingLabel="…"
                                  title={`Delete site ${s.name || s.slug}`}
                                  aria-label={`Delete site ${s.name || s.slug}`}
                                  className="touch-target inline-flex items-center justify-center p-1 text-secondary hover:text-danger rounded hover:bg-surface-container"
                                  leftIcon={<Glyph name="delete" className="text-[16px]" />}
                                >
                                  <span className="sr-only">Delete</span>
                                </PendingButton>
                              </form>
                            </div>
                          </td>
                        </tr>
                      );
                    })
                  ) : (
                    <tr>
                      <td colSpan={8} className="py-8 text-center text-secondary font-mono text-[12px]">
                        {sites.length ? "No sites match this filter." : <Link href="/sites/new" className="text-accent underline">Add your first site</Link>}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <p className="pt-3 border-t border-outline-variant/20 text-secondary font-mono text-[11px]">
              Showing {filteredSites.length} of {sites.length} sites
            </p>
          </div>
        </div>
    </div>
  );
}
