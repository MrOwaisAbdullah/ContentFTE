"use client";

// Sidebar brand header and topbar, split out of lib/shell.tsx (CON-12).

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTransition } from "react";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { switchInstanceAction } from "@/actions/instances";
import { ThemeToggle } from "./theme";
import { CustomSiteSelect } from "@/components/custom-site-select";
import { SidebarTooltip } from "@/components/sidebar-tooltip";
import { Glyph } from "@/components/glyph";
import { startNavProgress } from "@/components/nav-progress";

/* ── brand header ──────────────────────────────────────────────────────── */

export function BrandHeader({
  collapsed = false,
  onToggleCollapse,
  onNavigate,
}: {
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  onNavigate?: () => void;
}) {
  if (collapsed) {
    return (
      <div className="flex flex-col items-center gap-2.5 w-full">
        {/* Logo with Tooltip */}
        <SidebarTooltip label="ContentFTE" description="Autonomous Fleet Engine" enabled={collapsed}>
          <Link
            href="/"
            onClick={onNavigate}
            className="w-10 h-10 rounded-xl bg-primary-container flex items-center justify-center text-white shadow-[0_0_16px_rgba(242,100,58,0.35)] hover:brightness-110 transition-all cursor-pointer"
            aria-label="ContentFTE Home"
          >
            <Glyph name="bolt" className="text-white text-[20px]" />
          </Link>
        </SidebarTooltip>


        {/* Expand Toggle Button */}
        {onToggleCollapse && (
          <SidebarTooltip label="Expand Sidebar" description="Show navigation labels" enabled={collapsed}>
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label="Expand sidebar"
              className="w-10 h-8 rounded-lg flex items-center justify-center text-secondary hover:text-ink hover:bg-surface-container transition-colors cursor-pointer"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </SidebarTooltip>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-y-4">
      <div className="flex items-center justify-between">
        <Link href="/" onClick={onNavigate} className="flex min-w-0 items-center gap-x-2.5 py-1 group">
          <div className="w-8 h-8 rounded-lg bg-primary-container flex items-center justify-center text-white shadow-[0_0_16px_rgba(242,100,58,0.35)] group-hover:brightness-110 transition-all shrink-0">
            <Glyph name="bolt" className="text-white text-[18px]" />
          </div>
          <div className="flex flex-1 flex-col min-w-0">
            <span className="text-[16px] font-headline font-bold tracking-tight text-ink leading-tight truncate">
              ContentFTE
            </span>
            <span className="text-[10px] font-mono tracking-tight text-secondary truncate">
              Autonomous Fleet Engine
            </span>
          </div>
        </Link>
        {onToggleCollapse && (
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label="Collapse sidebar"
            className="p-1.5 rounded-lg text-secondary hover:text-ink hover:bg-surface-container transition-colors cursor-pointer shrink-0"
            title="Collapse sidebar"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
        )}
      </div>

    </div>
  );
}

/* ── topbar ────────────────────────────────────────────────────────────── */

export function Topbar({
  sites,
  instances,
  currentInstance,
  engineOk,
  onMenu,
  onOpenPalette,
}: {
  sites: { slug: string; name: string }[];
  instances: string[];
  currentInstance: string;
  engineOk: boolean;
  onMenu: () => void;
  onOpenPalette: () => void;
}) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const router = useRouter();
  const [, startNavTransition] = useTransition();
  const site = searchParams.get("site") ?? "";

  const switchSite = (slug: string) => {
    const params = new URLSearchParams(searchParams);
    if (slug) params.set("site", slug);
    else params.delete("site");
    const qs = params.toString();
    const href = qs ? `${pathname}?${qs}` : pathname;
    startNavTransition(() => {
      startNavProgress("site-switch");
      router.push(href, { scroll: false });
    });
  };

  return (
    <header className="sticky top-0 z-30 flex h-16 w-full select-none items-center justify-between gap-2 border-b border-line bg-page/90 px-3 backdrop-blur-md sm:gap-4 sm:px-4 lg:px-8">
      {/* Left: Mobile Toggle & Cluster Badge */}
      <div className="flex min-w-0 shrink items-center gap-2 sm:gap-2.5">
        <button
          type="button"
          onClick={onMenu}
          aria-label="Open navigation drawer"
          className="touch-target inline-flex shrink-0 items-center justify-center rounded-lg border border-line bg-surface-container p-1.5 text-secondary hover:text-ink lg:hidden"
        >
          <Glyph name="menu" className="text-[20px]" />
        </button>

        {instances.length > 1 ? (
          <div className="hidden shrink-0 items-center gap-2 rounded-lg border border-outline-variant/30 bg-surface-container px-2.5 py-1.5 font-mono text-[12px] text-ink sm:flex">
            <form action={switchInstanceAction} className="inline-flex items-center">
              <select aria-label="Instance"
                name="instance"
                defaultValue={currentInstance}
                onChange={(e) => e.target.form?.requestSubmit()}
                className="cursor-pointer bg-transparent font-mono text-[11px] text-secondary focus:outline-none"
              >
                {instances.map((name) => (
                  <option key={name} value={name} className="bg-card text-ink">
                    {name}
                  </option>
                ))}
              </select>
            </form>
          </div>
        ) : null}

        {/* Site Switcher Context (Custom Themed Dropdown) — compact on mobile, full from sm up */}
        {sites.length > 0 ? (
          <div className="flex min-w-0 shrink items-center">
            <CustomSiteSelect
              sites={sites}
              currentSite={site}
              onSelect={switchSite}
              className="max-w-[150px] sm:max-w-none"
              menuClassName="w-72 max-w-[calc(100vw-4.5rem)]"
            />
          </div>
        ) : null}
      </div>

      {/* Center: Search Trigger (⌘K) — hidden on small screens, icon button below */}
      <div className="mx-auto hidden min-w-0 max-w-xs flex-1 px-2 md:block">
        <button
          type="button"
          onClick={onOpenPalette}
          className="group relative flex h-8 w-full items-center rounded-lg border border-line bg-surface-lowest pl-8 pr-3 text-[12px] font-mono text-secondary transition-all hover:border-outline-variant/60 focus:border-primary-container focus:outline-none focus:ring-1 focus:ring-primary-container sm:pr-12"
        >
          <Glyph name="search" className="pointer-events-none absolute left-2.5 text-[15px] text-secondary/60 transition-colors group-hover:text-primary-container" />
          <span className="truncate text-left">Search fleet...</span>
          <kbd className="absolute right-2 hidden select-none rounded border border-line bg-surface-container px-1.5 py-0.5 font-mono text-[10px] text-secondary sm:inline-block">
            ⌘K
          </kbd>
        </button>
      </div>

      {/* Right: Status Pill & Utility Actions */}
      <div className="ml-auto flex shrink-0 items-center gap-2 sm:gap-3">
        <button
          type="button"
          onClick={onOpenPalette}
          aria-label="Search fleet"
          className="touch-target inline-flex items-center justify-center rounded-lg border border-line bg-surface-lowest p-1.5 text-secondary hover:text-ink md:hidden"
        >
          <Search className="h-4 w-4" aria-hidden />
        </button>

        {/* Theme Toggle */}
        <ThemeToggle />
      </div>
    </header>
  );
}
