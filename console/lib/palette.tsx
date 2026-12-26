"use client";

import { useCallback, useEffect, useState, useMemo, useTransition } from "react";
import { useRouter } from "next/navigation";
import { startNavProgress } from "@/components/nav-progress";
import { useShownSite } from "@/components/site-memory";
import { withSite } from "./site-memory";
import { statusLabel } from "./status-label";
import {
  BarChart3,
  CircleHelp,
  ClipboardCheck,
  FileClock,
  FilePlus,
  FileText,
  Globe,
  LayoutDashboard,
  ListOrdered,
  SlidersHorizontal,
  ScrollText,
  Search,
  Send,
  Sun,
  X,
} from "lucide-react";

type PaletteItem = {
  id: string;
  category: "Navigation" | "Sites" | "Content" | "Actions";
  title: string;
  subtitle?: string;
  icon: typeof Search;
  action: () => void;
};

export function CommandPalette({
  open,
  onClose,
  sites = [],
  articles = [],
}: {
  open: boolean;
  onClose: () => void;
  sites: { slug: string; name: string }[];
  articles?: { id: number; title: string; slug: string; site: string; status: string }[];
}) {
  const router = useRouter();
  const site = useShownSite();
  const [, startTransition] = useTransition();
  const [query, setQuery] = useState("");
  const [selectedIdx, setSelectedIdx] = useState(0);
  const go = useCallback(
    (href: string) => {
      startTransition(() => {
        startNavProgress("palette");
        router.push(href);
      });
    },
    [router, startTransition],
  );

  // Same names and order as the sidebar (NAV_SECTIONS in lib/shell-nav.tsx).
  const items = useMemo<PaletteItem[]>(() => {
    const list: PaletteItem[] = [
      {
        id: "nav-home",
        category: "Navigation",
        title: "Home",
        subtitle: "Next step, and how your content is moving",
        icon: LayoutDashboard,
        action: () => { go("/"); onClose(); },
      },
      {
        id: "nav-keywords",
        category: "Navigation",
        title: "Keywords",
        subtitle: "Keywords to write about",
        icon: ListOrdered,
        action: () => { go("/articles/keywords"); onClose(); },
      },
      {
        id: "nav-research",
        category: "Navigation",
        title: "Research",
        subtitle: "Findings from competitor and search research",
        icon: Search,
        action: () => { go("/articles/research"); onClose(); },
      },
      {
        id: "nav-briefs",
        category: "Navigation",
        title: "Briefs",
        subtitle: "Outlines ready to write",
        icon: ScrollText,
        action: () => { go("/articles/briefs"); onClose(); },
      },
      {
        id: "action-new-article",
        category: "Actions",
        title: "New article",
        subtitle: "Start a new article",
        icon: FilePlus,
        action: () => {
          go(withSite("/articles/new", site));
          onClose();
        },
      },
      {
        id: "nav-articles",
        category: "Navigation",
        title: "Articles",
        subtitle: "Every article and its status",
        icon: FileText,
        action: () => { go("/articles"); onClose(); },
      },
      {
        id: "nav-approvals",
        category: "Navigation",
        title: "Review",
        subtitle: "Drafts waiting for your decision",
        icon: ClipboardCheck,
        action: () => { go("/approvals"); onClose(); },
      },
      {
        id: "nav-publish",
        category: "Navigation",
        title: "Publish",
        subtitle: "Approved articles ready to publish",
        icon: Send,
        action: () => { go("/publish"); onClose(); },
      },
      {
        id: "nav-after-publishing",
        category: "Navigation",
        title: "After publishing",
        subtitle: "Missing pages, Google's index, and links between your posts",
        icon: Send,
        action: () => { go("/after-publishing"); onClose(); },
      },
      {
        id: "action-add-site",
        category: "Actions",
        title: "Add a site",
        subtitle: "WordPress or another website",
        icon: Globe,
        action: () => { go("/sites/new"); onClose(); },
      },
      {
        id: "nav-sites",
        category: "Navigation",
        title: "Sites",
        subtitle: "Your sites and their setup",
        icon: Globe,
        action: () => { go("/sites"); onClose(); },
      },
      {
        id: "nav-engine",
        category: "Navigation",
        title: "AI & engine",
        subtitle: "AI keys and usage limits",
        icon: SlidersHorizontal,
        action: () => { go("/engine"); onClose(); },
      },
      {
        id: "nav-guides",
        category: "Navigation",
        title: "Guides",
        subtitle: "How the work goes, and how to connect WordPress, Gemini, pictures and Discord",
        icon: CircleHelp,
        action: () => { go("/guides"); onClose(); },
      },
      {
        id: "nav-insights",
        category: "Navigation",
        title: "Insights",
        subtitle: "Spend, quality and results",
        icon: BarChart3,
        action: () => { go("/insights"); onClose(); },
      },
      {
        id: "nav-logs",
        category: "Navigation",
        title: "Logs",
        subtitle: "History of actions and errors",
        icon: FileClock,
        action: () => { go("/logs"); onClose(); },
      },
      {
        id: "site-fleet",
        category: "Sites",
        title: "All sites",
        subtitle: "Show every site together",
        icon: Globe,
        action: () => { go("/?site="); onClose(); },
      },
      ...sites.map((s) => ({
        id: `site-${s.slug}`,
        category: "Sites" as const,
        title: `Switch to ${s.name || s.slug}`,
        subtitle: `Show only ${s.slug}`,
        icon: Globe,
        action: () => { go(`/?site=${encodeURIComponent(s.slug)}`); onClose(); },
      })),
      ...(articles || []).map((a) => ({
        id: `article-${a.id}`,
        category: "Content" as const,
        title: a.title || `Article #${a.id}`,
        subtitle: `${a.site} · ${statusLabel(a.status)}`,
        icon: FileText,
        action: () => { go(`/articles/${a.id}`); onClose(); },
      })),
      {
        id: "action-theme",
        category: "Actions",
        title: "Switch light / dark mode",
        subtitle: "Change the colour theme",
        icon: Sun,
        action: () => {
          const isDark = document.documentElement.classList.contains("dark");
          if (isDark) {
            document.documentElement.classList.remove("dark");
            localStorage.setItem("theme", "light");
            document.cookie = "theme=light; path=/; max-age=31536000";
          } else {
            document.documentElement.classList.add("dark");
            localStorage.setItem("theme", "dark");
            document.cookie = "theme=dark; path=/; max-age=31536000";
          }
          onClose();
        },
      },
    ];
    return list;
  }, [go, sites, articles, onClose, site]);

  const filtered = useMemo(() => {
    if (!query.trim()) return items;
    const q = query.toLowerCase().trim();
    return items.filter(
      (it) => it.title.toLowerCase().includes(q) || (it.subtitle && it.subtitle.toLowerCase().includes(q))
    );
  }, [items, query]);

  useEffect(() => {
    setSelectedIdx(0);
  }, [query]);

  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        if (open) onClose();
      }
      if (!open) return;
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setSelectedIdx((prev) => (prev + 1 < filtered.length ? prev + 1 : 0));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setSelectedIdx((prev) => (prev - 1 >= 0 ? prev - 1 : filtered.length - 1));
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (filtered[selectedIdx]) {
          filtered[selectedIdx].action();
        }
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [open, onClose, filtered, selectedIdx]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center p-4 pt-16 sm:pt-24">
      <div
        className="fixed inset-0 bg-black/60 backdrop-blur-sm transition-opacity"
        onClick={onClose}
        aria-hidden
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="relative w-full max-w-xl overflow-hidden rounded-xl border border-line bg-card shadow-2xl"
      >
        <div className="flex items-center border-b border-line px-3.5 py-2.5">
          <Search className="mr-2.5 h-4 w-4 shrink-0 text-ink-faint" aria-hidden />
          <input aria-label="Command search"
            type="text"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Type a command, site name, or page..."
            className="flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-ink-faint"
          />
          <kbd className="hidden rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-[10px] text-ink-faint sm:inline">
            ESC
          </kbd>
          <button
            type="button"
            onClick={onClose}
            className="ml-2 rounded p-1 text-ink-faint hover:text-ink"
            aria-label="Close command palette"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-80 overflow-y-auto p-2">
          {filtered.length === 0 ? (
            <p className="p-4 text-center text-xs text-ink-faint">No matching commands or pages.</p>
          ) : (
            <ul className="space-y-0.5">
              {filtered.map((item, idx) => {
                const Icon = item.icon;
                const active = idx === selectedIdx;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={item.action}
                      onMouseEnter={() => setSelectedIdx(idx)}
                      className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm transition-colors ${
                        active
                          ? "bg-accent/15 text-accent font-medium"
                          : "text-ink hover:bg-surface/60"
                      }`}
                    >
                      <span className={`flex h-6 w-6 items-center justify-center rounded-md border ${
                        active ? "border-accent/40 bg-accent/20 text-accent" : "border-line bg-surface text-ink-faint"
                      }`}>
                        <Icon className="h-3.5 w-3.5" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-xs font-medium">{item.title}</p>
                        {item.subtitle ? (
                          <p className="truncate text-[11px] text-ink-faint">{item.subtitle}</p>
                        ) : null}
                      </div>
                      <span className="text-[10px] uppercase font-mono tracking-wider text-ink-faint">
                        {item.category}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
