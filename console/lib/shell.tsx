"use client";

// Console shell (Autonomous Kinetic Editorial Specification):
// Fixed left sidebar with brand bolt container, Dispatch Run CTA, kinetic active borders,
// system status health pill, operator profile, and topbar with cluster badge, site selector,
// centered search with ⌘K, and live status pill.
// Nav model lives in ./shell-nav, brand header + topbar in ./shell-chrome (CON-12).

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, useTransition } from "react";
import type { ReactNode } from "react";
import { LogOut, X } from "lucide-react";
import { logoutAction } from "@/actions/auth";
import { PendingButton } from "./interactive";
import { CommandPalette } from "./palette";
import { CustomSiteSelect } from "@/components/custom-site-select";
import { SidebarTooltip } from "@/components/sidebar-tooltip";
import { Glyph } from "@/components/glyph";
import { NavFeedbackProvider, startNavProgress } from "@/components/nav-progress";
import { PageTransition } from "@/components/page-transition";
import { ScrollRestorer } from "@/components/scroll-restorer";
import { BrandHeader, Topbar } from "./shell-chrome";
import { SidebarNav } from "./shell-nav";

/* ── shell ─────────────────────────────────────────────────────────────── */

export function ConsoleShell({
  children,
  sites,
  instances,
  currentInstance,
  engineOk,
  approvalsCount,
  publishCount = 0,
  articles = [],
  user = { name: "operator", role: "owner" },
}: {
  children: ReactNode;
  sites: { slug: string; name: string }[];
  instances: string[];
  currentInstance: string;
  engineOk: boolean;
  approvalsCount: number;
  publishCount?: number;
  articles?: { id: number; title: string; slug: string; site: string; status: string }[];
  user?: { name: string; role: string };
}) {
  const [navOpen, setNavOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const router = useRouter();
  const [, startNavTransition] = useTransition();

  const openMobileSite = (slug: string) => {
    const params = new URLSearchParams(searchParams);
    if (slug) params.set("site", slug);
    else params.delete("site");
    const href = params.toString() ? `${pathname}?${params.toString()}` : pathname;
    startNavTransition(() => {
      startNavProgress("site-switch");
      router.push(href, { scroll: false });
    });
    setNavOpen(false);
  };

  useEffect(() => {
    const saved = localStorage.getItem("console_sidebar_collapsed");
    if (saved === "true") setSidebarCollapsed(true);
  }, []);

  const toggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      localStorage.setItem("console_sidebar_collapsed", String(next));
      return next;
    });
  };

  // Close the mobile drawer whenever navigation happens.
  useEffect(() => {
    setNavOpen(false);
  }, [pathname]);

  // While the mobile drawer is open: lock the page behind it and close on Escape.
  useEffect(() => {
    if (!navOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setNavOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [navOpen]);

  return (
    <NavFeedbackProvider>
    <div className="flex min-h-screen w-full max-w-full overflow-x-hidden bg-page text-ink selection:bg-primary-container selection:text-white">
      {/* Desktop Fixed Left Sidebar */}
      <aside
        className={`fixed left-0 top-0 bottom-0 hidden h-screen shrink-0 flex-col justify-between border-r border-line bg-surface select-none lg:flex transition-all duration-200 z-30 px-0 py-3 overflow-hidden ${
          sidebarCollapsed ? "w-[68px] items-center" : "w-64"
        }`}
      >
        {/* Brand & Dispatch Run & Nav Items */}
        <div className={`flex flex-col flex-1 min-h-0 ${sidebarCollapsed ? "gap-y-2 w-full" : "gap-y-3 w-full"}`}>
          <div className={sidebarCollapsed ? "w-full px-2 shrink-0" : "w-full px-4 shrink-0"}>
            <BrandHeader
              collapsed={sidebarCollapsed}
              onToggleCollapse={toggleSidebar}
            />
          </div>
          <div className="flex-1 min-h-0 overflow-hidden flex flex-col w-full">
            <SidebarNav
              approvalsCount={approvalsCount}
              publishCount={publishCount}
              sitesCount={sites.length}
              role={user.role}
              collapsed={sidebarCollapsed}
            />
          </div>
        </div>

        {/* Sidebar Footer Controls */}
        {sidebarCollapsed ? (
          <div className="flex flex-col items-center gap-1.5 pt-2.5 border-t border-line w-full px-2 shrink-0">
            {/* Health Indicator with Tooltip */}
            <SidebarTooltip
              label={engineOk ? "Autonomous Engine: HEALTHY" : "Autonomous Engine: DOWN"}
              description="Background orchestrator heartbeat"
              enabled={sidebarCollapsed}
            >
              <div className="w-10 h-9 rounded-xl bg-surface-container border border-line flex items-center justify-center cursor-pointer">
                <span
                  className={`w-2 h-2 rounded-full ${
                    engineOk ? "bg-tertiary shadow-[0_0_8px_#4edea3]" : "bg-danger"
                  }`}
                />
              </div>
            </SidebarTooltip>

            {/* Settings Icon with Tooltip */}
            <SidebarTooltip
              label="Engine Settings"
              description="Configure engine instances & keys"
              enabled={sidebarCollapsed}
            >
              <Link
                href="/engine"
                className="w-10 h-9 rounded-xl flex items-center justify-center text-secondary hover:text-ink hover:bg-surface-container transition-colors cursor-pointer"
                aria-label="Engine Settings"
              >
                <Glyph name="settings" className="text-[18px]" />
              </Link>
            </SidebarTooltip>

            {/* Operator Profile with Tooltip */}
            <SidebarTooltip
              label={`${user.name} — Account`}
              description="Change password, email and sessions"
              enabled={sidebarCollapsed}
            >
              <Link
                href="/account"
                aria-label="Account"
                className="w-8 h-8 rounded-full bg-primary-container/20 border border-primary-container/40 flex items-center justify-center text-primary-container text-xs font-bold cursor-pointer"
              >
                CF
              </Link>
            </SidebarTooltip>

            {/* Sign Out with Tooltip */}
            <SidebarTooltip
              label="Sign Out"
              description="Terminate operator session"
              enabled={sidebarCollapsed}
            >
              <form action={logoutAction} className="w-full flex justify-center">
                <PendingButton
                  title="Sign out of Console"
                  aria-label="Sign out"
                  className="w-10 h-8 rounded-lg flex items-center justify-center text-secondary hover:text-danger hover:bg-surface-container transition-colors cursor-pointer"
                  leftIcon={<Glyph name="logout" className="text-[17px]" />}
                >
                  <span className="sr-only">Sign out</span>
                </PendingButton>
              </form>
            </SidebarTooltip>
          </div>
        ) : (
          <div className="flex flex-col gap-2 pt-2.5 border-t border-line px-3 w-full shrink-0">
            {/* Engine Health Card */}
            <div className="px-2.5 py-1.5 bg-surface-lowest rounded-lg border border-line flex items-center justify-between text-[11px] font-mono">
              <div className="flex items-center gap-2">
                <span
                  className={`w-2 h-2 rounded-full ${
                    engineOk ? "bg-tertiary shadow-[0_0_8px_#4edea3]" : "bg-danger"
                  }`}
                />
                <span className="text-secondary">{engineOk ? "Autonomous Engine" : "Engine Offline"}</span>
              </div>
              <span className={engineOk ? "text-tertiary font-semibold" : "text-danger font-semibold"}>
                {engineOk ? "HEALTHY" : "DOWN"}
              </span>
            </div>

            {/* Quick Support & Settings */}
            <div className="grid grid-cols-2 gap-1">
              <a
                href="https://github.com/MrOwaisAbdullah/SEO-Blog-Agent/tree/master/docs"
                target="_blank"
                rel="noreferrer"
                className="flex items-center gap-1.5 px-2 py-1 text-secondary hover:text-ink hover:bg-surface-container rounded-lg text-[12px] transition-colors"
              >
                <Glyph name="help" className="text-[15px]" />
                <span className="truncate">Docs</span>
              </a>
              <Link
                href="/engine"
                className="flex items-center gap-1.5 px-2 py-1 text-secondary hover:text-ink hover:bg-surface-container rounded-lg text-[12px] transition-colors"
              >
                <Glyph name="settings" className="text-[15px]" />
                <span className="truncate">Settings</span>
              </Link>
            </div>

            {/* Operator Profile & Sign Out */}
            <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-surface-container border border-outline-variant/30">
              <Link
                href="/account"
                title="Account — password, email, sessions"
                className="flex items-center gap-2.5 min-w-0 rounded-md focus-visible:outline-2 focus-visible:outline-accent"
              >
                <div className="w-7 h-7 rounded-full bg-primary-container/20 border border-primary-container/40 flex items-center justify-center text-primary-container text-xs font-bold shrink-0">
                  CF
                </div>
                <div className="flex flex-col min-w-0">
                  <span className="text-[12px] font-semibold text-ink truncate hover:text-accent">{user.name}</span>
                  <span className="text-[11px] font-mono text-secondary truncate">{user.role} · Account</span>
                </div>
              </Link>
              <form action={logoutAction} className="shrink-0">
                <PendingButton
                  title="Sign out of Console"
                  aria-label="Sign out"
                  className="p-1 rounded text-secondary hover:text-danger hover:bg-surface-lowest transition-colors"
                  leftIcon={<Glyph name="logout" className="text-[16px]" />}
                >
                  <span className="sr-only">Sign out</span>
                </PendingButton>
              </form>
            </div>
          </div>
        )}
      </aside>

      {/* Mobile Navigation Drawer */}
      {navOpen ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div
            className="absolute inset-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setNavOpen(false)}
            aria-hidden
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Navigation"
            className="absolute left-0 top-0 flex h-full max-h-full w-72 max-w-[85vw] flex-col border-r border-line bg-surface shadow-2xl shadow-black/80"
          >
            <div className="flex shrink-0 items-start justify-between gap-2 px-5 pb-2 pt-5">
              <div className="min-w-0 flex-1">
                <BrandHeader onNavigate={() => setNavOpen(false)} />
              </div>
              <button
                type="button"
                onClick={() => setNavOpen(false)}
                aria-label="Close navigation"
                className="shrink-0 rounded-lg p-1.5 text-secondary hover:text-ink hover:bg-surface-container"
              >
                <X className="h-5 w-5" aria-hidden />
              </button>
            </div>

            {/* The nav scrolls on its own so the brand and footer stay put on short screens. */}
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden pb-2">
              <SidebarNav
                approvalsCount={approvalsCount}
                publishCount={publishCount}
                sitesCount={sites.length}
                role={user.role}
                onNavigate={() => setNavOpen(false)}
              />
            </div>

            <div className="flex shrink-0 flex-col gap-2 border-t border-line bg-surface px-3 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))]">
              {sites.length > 1 ? (
                <div className="min-w-0 rounded-lg bg-surface-container border border-outline-variant/30 px-2 py-2">
                  <CustomSiteSelect
                    sites={sites}
                    currentSite={searchParams.get("site") ?? ""}
                    openUp
                    className="w-full"
                    menuClassName="w-full"
                    onSelect={openMobileSite}
                  />
                </div>
              ) : null}
              <div className="flex items-center justify-between gap-2 rounded-lg bg-surface-container border border-outline-variant/30 px-2 py-2">
                <Link
                  href="/account"
                  onClick={() => setNavOpen(false)}
                  className="flex min-w-0 items-center gap-2.5"
                  title="Account"
                >
                  <div className="w-7 h-7 shrink-0 rounded-full bg-primary-container/20 border border-primary-container/40 flex items-center justify-center text-primary-container text-xs font-bold">
                    CF
                  </div>
                  <div className="flex min-w-0 flex-col">
                    <span className="truncate text-[12px] font-semibold text-ink">{user.name}</span>
                    <span className="truncate font-mono text-[10px] text-secondary">{user.role} · Account</span>
                  </div>
                </Link>
                <form action={logoutAction} className="shrink-0">
                  <PendingButton
                    title="Sign out"
                    aria-label="Sign out"
                    className="p-1.5 rounded text-secondary hover:text-danger hover:bg-surface-lowest transition-colors"
                    leftIcon={<LogOut className="h-4 w-4" />}
                  >
                    <span className="sr-only">Sign out</span>
                  </PendingButton>
                </form>
              </div>
            </div>
          </div>
        </div>
      ) : null}

      {/* Main Content Area */}
      <div
        className={`flex min-w-0 flex-1 flex-col w-full max-w-full overflow-x-hidden transition-all duration-200 ${
          sidebarCollapsed ? "lg:pl-[68px]" : "lg:pl-64"
        }`}
      >
        <Topbar
          sites={sites}
          instances={instances}
          currentInstance={currentInstance}
          engineOk={engineOk}
          onMenu={() => setNavOpen(true)}
          onOpenPalette={() => setPaletteOpen(true)}
        />
        <main id="main-content" className="w-full min-w-0 flex-1 p-4 sm:p-6 lg:p-10 max-w-[1600px] mx-auto">
          <ScrollRestorer />
          <PageTransition>{children}</PageTransition>
        </main>
      </div>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        sites={sites}
        articles={articles}
      />
    </div>
    </NavFeedbackProvider>
  );
}
