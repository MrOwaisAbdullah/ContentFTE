"use client";

// Nav model and the sidebar navigation list, split out of lib/shell.tsx (CON-12).

import { useEffect, useState } from "react";
import Link, { useLinkStatus } from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  CircleHelp,
  ClipboardCheck,
  FileClock,
  FilePlus,
  FileText,
  Globe,
  HeartPulse,
  LayoutDashboard,
  ListOrdered,
  Loader2,
  SlidersHorizontal,
  ScrollText,
  Search,
  Send,
  Users,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { SidebarTooltip } from "@/components/sidebar-tooltip";
import { Glyph } from "@/components/glyph";
import { useNavPending } from "@/components/nav-progress";
import { useShownSite } from "@/components/site-memory";
import { matchNavHref } from "./nav-active";
import { withSite as keepSite } from "./site-memory";

/* ── nav model ─────────────────────────────────────────────────────────── */

export type NavItem = {
  href: string;
  label: string;
  icon: string;
  lucideIcon: LucideIcon;
  badge?: "approvals" | "publish" | "sites";
};

export type NavSection = {
  title?: string;
  items: NavItem[];
};

/* The order of the work, from top to bottom: plan, write, check and publish. Then what is set up once, and the history. */
export const NAV_SECTIONS: NavSection[] = [
  { items: [{ href: "/", label: "Home", icon: "dashboard", lucideIcon: LayoutDashboard }] },
  {
    title: "Plan",
    items: [
      { href: "/articles/keywords", label: "Keywords", icon: "key", lucideIcon: ListOrdered },
      { href: "/articles/research", label: "Research", icon: "manage_search", lucideIcon: Search },
      { href: "/articles/briefs", label: "Briefs", icon: "description", lucideIcon: ScrollText },
    ],
  },
  {
    title: "Write",
    items: [
      { href: "/articles/new", label: "New article", icon: "add", lucideIcon: FilePlus },
      { href: "/articles", label: "Articles", icon: "text_snippet", lucideIcon: FileText },
    ],
  },
  {
    title: "Check and publish",
    items: [
      { href: "/approvals", label: "Review", icon: "fact_check", lucideIcon: ClipboardCheck, badge: "approvals" },
      { href: "/publish", label: "Publish", icon: "send", lucideIcon: Send, badge: "publish" },
      { href: "/after-publishing", label: "After publishing", icon: "monitor_heart", lucideIcon: HeartPulse },
    ],
  },
  {
    title: "Set up",
    items: [
      { href: "/sites", label: "Sites", icon: "domain", lucideIcon: Globe, badge: "sites" },
      { href: "/engine", label: "AI & engine", icon: "tune", lucideIcon: SlidersHorizontal },
      { href: "/guides", label: "Guides", icon: "help", lucideIcon: CircleHelp },
    ],
  },
  {
    title: "Results",
    items: [
      { href: "/insights", label: "Insights", icon: "insights", lucideIcon: BarChart3 },
      { href: "/logs", label: "Logs", icon: "terminal", lucideIcon: FileClock },
    ],
  },
];

const USERS_ITEM: NavItem = { href: "/users", label: "Users", icon: "group", lucideIcon: Users };

/** Nav href to highlight for a pathname (longest match wins). */
export function activeHref(pathname: string): string {
  return matchNavHref(
    pathname,
    NAV_SECTIONS.flatMap((section) => section.items.map((item) => item.href)),
  );
}

/* ── sidebar nav ───────────────────────────────────────────────────────── */

export function SidebarNav({
  approvalsCount,
  publishCount = 0,
  sitesCount,
  role,
  collapsed = false,
  onNavigate,
}: {
  approvalsCount: number;
  publishCount?: number;
  sitesCount: number;
  role?: string;
  collapsed?: boolean;
  onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const site = useShownSite();
  const active = activeHref(pathname);
  const navPending = useNavPending();
  const [clickedHref, setClickedHref] = useState<string | null>(null);
  const withSite = (href: string) => keepSite(href, site);

  useEffect(() => {
    if (!navPending) setClickedHref(null);
  }, [navPending, pathname, site]);

  const markClick = (href: string) => {
    setClickedHref(href);
    onNavigate?.();
  };

  return (
    <nav
      className={`custom-sidebar-scroll flex min-h-0 w-full flex-1 flex-col overflow-y-auto overflow-x-hidden overscroll-contain ${
        collapsed
          ? "gap-1 px-0 py-1"
          : "gap-1.5 px-3 py-0.5"
      }`}
    >
      {NAV_SECTIONS.map((section, si) => (
        <div key={section.title ?? si} className={collapsed ? "w-full space-y-0.5" : "space-y-0.5"}>
          {section.title ? (
            collapsed ? (
              <div className="my-1.5 border-t border-line/40 mx-3" />
            ) : (
              <p className="px-3 pt-1 text-[10px] font-mono font-semibold uppercase tracking-wider text-secondary/60">
                {section.title}
              </p>
            )
          ) : null}
          <div className={`flex flex-col ${collapsed ? "gap-0.5 items-center w-full" : "gap-0.5"}`}>
            {(section.title === "Set up" && role === "owner" ? [...section.items, USERS_ITEM] : section.items).map((item) => {
              const isActive = item.href === active;
              const isClickPending = navPending && clickedHref === item.href;

              if (collapsed) {
                return (
                  <div key={item.href} className="w-full flex justify-center">
                    <SidebarTooltip
                      label={item.label}
                      badge={
                        item.badge === "approvals" && approvalsCount > 0 ? (
                          <span className="px-1.5 py-0.5 rounded text-[10px] bg-primary-container/20 text-primary-container font-bold">
                            {approvalsCount}
                          </span>
                        ) : item.badge === "publish" && publishCount > 0 ? (
                          <span className="px-1.5 py-0.5 rounded text-[10px] bg-gold/20 text-gold font-bold">
                            {publishCount}
                          </span>
                        ) : item.badge === "sites" && sitesCount > 0 ? (
                          <span className="px-1.5 py-0.5 rounded text-[10px] bg-tertiary/20 text-tertiary font-bold">
                            {sitesCount}
                          </span>
                        ) : undefined
                      }
                      enabled={collapsed}
                    >
                      <Link
                        href={withSite(item.href)}
                        onClick={() => markClick(item.href)}
                        aria-current={isActive ? "page" : undefined}
                        aria-label={item.label}
                        aria-busy={isClickPending || undefined}
                        className={`touch-h flex items-center justify-center w-10 h-9 rounded-xl transition-all relative ${
                          isClickPending ? "opacity-60 " : ""
                        }${
                          isActive
                            ? "bg-primary-container/15 text-primary-container font-semibold border border-primary-container/30 shadow-xs"
                            : "text-secondary hover:text-ink hover:bg-surface-container"
                        }`}
                      >
                        <NavGlyph
                          name={item.icon}
                          className={`text-[20px] ${isActive ? "text-primary-container" : "text-secondary"}`}
                        />
                        {item.badge === "approvals" && approvalsCount > 0 ? (
                          <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-primary-container text-white text-[9px] font-mono font-bold flex items-center justify-center shadow-xs">
                            {approvalsCount}
                          </span>
                        ) : item.badge === "publish" && publishCount > 0 ? (
                          <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-gold text-page text-[9px] font-mono font-bold flex items-center justify-center shadow-xs">
                            {publishCount}
                          </span>
                        ) : item.badge === "sites" && sitesCount > 0 ? (
                          <span className="absolute -top-1 -right-1 w-2 h-2 rounded-full bg-tertiary shadow-[0_0_6px_#4edea3]" />
                        ) : isActive ? (
                          <span className="absolute left-0 top-1/2 -translate-y-1/2 w-0.5 h-4 rounded-r bg-primary-container" />
                        ) : null}
                      </Link>
                    </SidebarTooltip>
                  </div>
                );
              }

              return (
                <Link
                  key={item.href}
                  href={withSite(item.href)}
                  onClick={() => markClick(item.href)}
                  aria-current={isActive ? "page" : undefined}
                  aria-busy={isClickPending || undefined}
                  className={`touch-h flex items-center gap-2.5 px-3 py-1 rounded-lg text-[13px] font-medium transition-all ${
                    isClickPending ? "opacity-60 " : ""
                  }${
                    isActive
                      ? "bg-surface-container text-primary-container font-semibold border-l-2 border-primary-container shadow-xs"
                      : "text-secondary hover:text-ink hover:bg-surface-container/60"
                  }`}
                >
                  <NavGlyph
                    name={item.icon}
                    className={`text-[17px] shrink-0 ${isActive ? "text-primary-container" : "text-secondary"}`}
                  />
                  <span className="truncate">{item.label}</span>

                  {/* Badges */}
                  {isActive && !item.badge ? (
                    <span className="ml-auto w-1.5 h-1.5 rounded-full bg-primary-container shrink-0" />
                  ) : null}

                  {item.badge === "approvals" && approvalsCount > 0 ? (
                    <span className="ml-auto text-[11px] font-mono bg-primary-container/20 text-primary-container px-1.5 py-0.5 rounded font-bold shrink-0">
                      {approvalsCount}
                    </span>
                  ) : null}

                  {item.badge === "publish" && publishCount > 0 ? (
                    <span
                      className="ml-auto text-[11px] font-mono bg-gold/15 border border-gold/30 text-gold px-1.5 py-0.5 rounded font-bold shrink-0"
                      aria-label={`${publishCount} ready to publish`}
                    >
                      {publishCount}
                    </span>
                  ) : null}

                  {item.badge === "sites" && sitesCount > 0 ? (
                    <span className="ml-auto text-[11px] font-mono bg-surface-container-high border border-outline-variant/40 text-tertiary px-1.5 py-0.5 rounded shrink-0">
                      {sitesCount}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </div>
        </div>
      ))}
    </nav>
  );
}

/** Inside a <Link>: swaps the nav glyph for a spinner while that link's navigation is pending. */
function NavGlyph({ name, className }: { name: string; className: string }) {
  const { pending } = useLinkStatus();
  if (pending) {
    return (
      <span className="inline-flex shrink-0 items-center justify-center" aria-hidden>
        <Loader2 className={`animate-spin text-primary-container ${className.replace(/text-\[[^\]]+\]/g, "").trim()} h-4 w-4`} />
      </span>
    );
  }
  return <Glyph name={name} className={className} />;
}
