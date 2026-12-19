"use client";

// Sidebar brand header and topbar, split out of lib/shell.tsx (CON-12).

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { switchInstanceAction } from "@/actions/instances";
import { ThemeToggle } from "./theme";
import { CustomSiteSelect } from "@/components/custom-site-select";
import { SidebarTooltip } from "@/components/sidebar-tooltip";
import { Glyph } from "@/components/glyph";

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
  const site = searchParams.get("site") ?? "";

  const switchSite = (slug: string) => {
    const params = new URLSearchParams(searchParams);
    if (slug) params.set("site", slug);
    else params.delete("site");
    const qs = params.toString();
    router.push(qs ? `${pathname}?${qs}` : pathname);
  };

  return (
    <header className="sticky top-0 w-full z-30 bg-page/90 backdrop-blur-md border-b border-line flex items-center justify-between h-16 px-4 lg:px-8 select-none gap-4">
      {/* Left: Mobile Toggle & Cluster Badge */}
      <div className="flex items-center gap-2.5 shrink-0 min-w-0">
        <button
          type="button"
          onClick={onMenu}
          aria-label="Open navigation drawer"
          className="p-1.5 rounded-lg border border-line bg-surface-container text-secondary hover:text-ink lg:hidden"
        >
          <Glyph name="menu" className="text-[20px]" />
        </button>

        {instances.length > 1 ? (
          <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-surface-container border border-outline-variant/30 text-[12px] font-mono text-ink shrink-0">
            <form action={switchInstanceAction} className="inline-flex items-center">
              <select aria-label="Instance"
                name="instance"
                defaultValue={currentInstance}
                onChange={(e) => e.target.form?.requestSubmit()}
                className="bg-transparent text-secondary text-[11px] font-mono focus:outline-none cursor-pointer"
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

        {/* Site Switcher Context (Custom Themed Dropdown) — desktop only; mobile uses the drawer */}
        {sites.length > 0 ? (
          <div className="hidden sm:flex items-center shrink-0">
            <CustomSiteSelect
              sites={sites}
              currentSite={site}
              onSelect={switchSite}
            />
          </div>
        ) : null}
      </div>

      {/* Center: Search Trigger (⌘K) */}
      <div className="flex-1 max-w-xs mx-auto px-2 min-w-0">
        <button
          type="button"
          onClick={onOpenPalette}
          className="relative flex items-center w-full h-8 pl-8 pr-3 sm:pr-12 bg-surface-lowest text-secondary text-[12px] font-mono rounded-lg border border-line hover:border-outline-variant/60 focus:outline-none focus:border-primary-container focus:ring-1 focus:ring-primary-container transition-all group"
        >
          <Glyph name="search" className="absolute left-2.5 text-secondary/60 text-[15px] pointer-events-none group-hover:text-primary-container transition-colors" />
          <span className="truncate text-left">Search fleet...</span>
          <kbd className="absolute right-2 hidden sm:inline-block px-1.5 py-0.5 rounded bg-surface-container border border-line text-[10px] font-mono text-secondary select-none">
            ⌘K
          </kbd>
        </button>
      </div>

      {/* Right: Status Pill & Utility Actions */}
      <div className="flex items-center gap-3 shrink-0 ml-auto">

        {/* Theme Toggle */}
        <ThemeToggle />

        {/* Deploy / Dispatch Run CTA */}
      </div>
    </header>
  );
}
