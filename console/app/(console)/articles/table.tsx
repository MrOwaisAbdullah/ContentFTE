"use client";

import { useEffect, useState, useMemo, useTransition } from "react";
import Link from "next/link";
import { Pill, fmtCost, fmtDate, fmtScore, statusLabel } from "@/lib/ui";
import { type ArticleListItem } from "@/lib/engine";
import { isReviewStatus } from "@/lib/review-queue";
import { shownStatus } from "@/lib/article-delivery";
import { nameOf, type SiteNames } from "@/lib/site-names";
import { ArrowUpDown, ChevronLeft, ChevronRight, ExternalLink, Loader2, Search } from "lucide-react";

/* Filter buttons. "Ready to review" covers both drafted and generated (old ?status= links still work). */
const STATUS_FILTERS: { key: string; statuses: string[] }[] = [
  { key: "", statuses: [] },
  { key: "published", statuses: ["published"] },
  { key: "wp_draft", statuses: ["wp_draft"] },
  { key: "not_sent", statuses: ["not_sent"] },
  { key: "approved", statuses: ["approved"] },
  { key: "ready", statuses: ["drafted", "generated"] },
  { key: "needs_review", statuses: ["needs_review"] },
  { key: "briefed", statuses: ["briefed"] },
];

function normalizeStatusFilter(status: string): string {
  return status === "drafted" || status === "generated" ? "ready" : status;
}

export function ArticlesTable({
  articles,
  activeSite,
  initialStatus = "",
  names = {},
}: {
  names?: SiteNames;
  articles: ArticleListItem[];
  activeSite?: string;
  initialStatus?: string;
}) {
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState(normalizeStatusFilter(initialStatus));
  const [sortBy, setSortBy] = useState<"date" | "quality" | "cost" | "title">("date");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [isPending, startTransition] = useTransition();
  const isDebouncing = query !== debouncedQuery;
  const busy = isPending || isDebouncing;

  // 300 ms debounce for typed search (plan F.22).
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (query === debouncedQuery) return;
      startTransition(() => {
        setDebouncedQuery(query);
        setPage(1);
      });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query, debouncedQuery, startTransition]);

  const statuses = useMemo(
    () =>
      STATUS_FILTERS.map((f) => ({
        key: f.key,
        label: f.key === "" ? "All" : statusLabel(f.statuses[0]),
        count: f.key === ""
          ? articles.length
          : articles.filter((a) => f.statuses.includes(shownStatus(a))).length,
      // The two delivery problems only take a button when there is one.
      })).filter((f) => f.count > 0 || (f.key !== "wp_draft" && f.key !== "not_sent")),
    [articles],
  );

  const filtered = useMemo(() => {
    let result = articles;
    if (statusFilter) {
      const group = STATUS_FILTERS.find((f) => f.key === statusFilter);
      const wanted = group ? group.statuses : [statusFilter];
      result = result.filter((a) => wanted.includes(shownStatus(a)));
    }
    if (debouncedQuery.trim()) {
      const q = debouncedQuery.toLowerCase().trim();
      result = result.filter(
        (a) =>
          (a.title && a.title.toLowerCase().includes(q)) ||
          (a.slug && a.slug.toLowerCase().includes(q)) ||
          (a.summary && a.summary.toLowerCase().includes(q)) ||
          (a.site_slug && `${a.site_slug} ${nameOf(names, a.site_slug)}`.toLowerCase().includes(q))
      );
    }

    return [...result].sort((a, b) => {
      let cmp = 0;
      if (sortBy === "date") {
        cmp = (a.created_at || "").localeCompare(b.created_at || "");
      } else if (sortBy === "quality") {
        cmp = (Number(a.quality) || 0) - (Number(b.quality) || 0);
      } else if (sortBy === "cost") {
        cmp = (Number(a.cost_usd) || 0) - (Number(b.cost_usd) || 0);
      } else if (sortBy === "title") {
        cmp = (a.title || "").localeCompare(b.title || "");
      }
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [articles, names, statusFilter, debouncedQuery, sortBy, sortDir]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const currentPage = Math.min(page, totalPages);
  const paged = filtered.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  const toggleSort = (col: typeof sortBy) => {
    startTransition(() => {
      if (sortBy === col) {
        setSortDir(sortDir === "asc" ? "desc" : "asc");
      } else {
        setSortBy(col);
        setSortDir("desc");
      }
    });
  };

  const scoreBadge = (score: number | null | undefined) => {
    if (score == null || !Number.isFinite(score)) {
      return <span className="text-[11px] font-mono text-ink-faint" title="No eval recorded for this run">Not scored</span>;
    }
    const n = Math.round(score);
    if (n >= 90) {
      return (
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-800 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-300">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-600 dark:bg-emerald-400" />
          {n}/100
        </span>
      );
    }
    if (n >= 80) {
      return (
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300">
          <span className="h-1.5 w-1.5 rounded-full bg-amber-600 dark:bg-amber-400" />
          {n}/100
        </span>
      );
    }
    return (
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-rose-800 dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-300">
        <span className="h-1.5 w-1.5 rounded-full bg-rose-600 dark:bg-rose-400" />
        {n}/100
      </span>
    );
  };

  return (
    <div className="space-y-4">
      {/* Top Filter and Search Bar */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {statuses.map((s) => (
            <button
              key={s.key}
              type="button"
              onClick={() => startTransition(() => { setStatusFilter(s.key); setPage(1); })}
              aria-pressed={statusFilter === s.key}
              className={`touch-h inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-medium transition-colors ${
                statusFilter === s.key
                  ? "border-accent bg-accent text-white"
                  : "border-line bg-card text-ink-dim hover:border-ink-faint hover:text-ink"
              }`}
            >
              {s.label}
              <span className={`text-[10px] ${statusFilter === s.key ? "text-white/80" : "text-ink-faint"}`}>
                {s.count}
              </span>
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative min-w-[220px] flex-1">
            <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-faint" />
            <input aria-label="Search articles"
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search articles or topics..."
              className="touch-h w-full rounded-md border border-line bg-card py-1.5 pl-8 pr-3 text-xs text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none"
            />
          </div>
          <div role="status" aria-live="polite" className="min-w-[78px] shrink-0 text-right font-mono text-[10px] text-accent">
            {busy ? (
              <span className="inline-flex items-center gap-1">
                <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
                Updating…
              </span>
            ) : null}
          </div>
        </div>
      </div>

      {/* Main Table */}
      <div className="overflow-hidden rounded-lg border border-line bg-card shadow-sm">
        <div
          className={`stack-table overflow-x-auto transition-opacity duration-150 ${busy ? "opacity-60" : ""}`}
          aria-busy={busy || undefined}
        >
          <table className="w-full sm:min-w-[860px] text-left text-xs">
            <thead className="border-b border-line bg-surface/30 font-semibold text-ink-faint">
              <tr>
                <th className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => toggleSort("title")}
                    className="touch-h inline-flex items-center gap-1 text-left hover:text-ink"
                  >
                    Article
                    <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="px-3 py-3">Site</th>
                <th className="px-3 py-3">Status</th>
                <th className="px-3 py-3 text-center">
                  <button
                    type="button"
                    onClick={() => toggleSort("quality")}
                    className="touch-h inline-flex items-center gap-1 hover:text-ink"
                  >
                    Quality
                    <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="hidden px-3 py-3 text-right sm:table-cell">
                  <button
                    type="button"
                    onClick={() => toggleSort("cost")}
                    className="touch-h inline-flex items-center gap-1 hover:text-ink"
                  >
                    Cost
                    <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="px-3 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => toggleSort("date")}
                    className="touch-h inline-flex items-center gap-1 hover:text-ink"
                  >
                    Created
                    <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line/50">
              {paged.length === 0 ? (
                <tr>
                  <td colSpan={7} className="p-8 text-center text-ink-faint">
                    No articles match your search or filter.
                  </td>
                </tr>
              ) : (
                paged.map((a) => (
                  <tr key={a.id} className="transition-colors hover:bg-surface/40">
                    <td className="px-4 py-3 max-w-sm">
                      <Link
                        href={`/articles/${a.id}`}
                        className="touch-h block font-medium leading-snug text-ink transition-colors hover:text-accent"
                      >
                        {a.title || `#${a.id}`}
                      </Link>
                      <p className="mt-0.5 truncate text-[11px] text-ink-faint" title={a.summary || a.slug}>
                        {a.summary || a.slug}
                      </p>
                    </td>
                    <td className="px-3 py-3 font-mono text-ink-faint whitespace-nowrap">
                      {nameOf(names, a.site_slug)}
                    </td>
                    <td className="px-3 py-3 whitespace-nowrap">
                      <Pill status={shownStatus(a)} />
                    </td>
                    <td className="px-3 py-3 text-center whitespace-nowrap max-sm:hidden">
                      {scoreBadge(a.quality)}
                    </td>
                    <td className="hidden px-3 py-3 text-right font-mono text-ink-faint sm:table-cell whitespace-nowrap">
                      <span title={a.cost_usd ? undefined : "No cost recorded for this run"}>{fmtCost(a.cost_usd)}</span>
                    </td>
                    <td className="px-3 py-3 text-right text-ink-faint whitespace-nowrap">
                      {fmtDate(a.created_at)}
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      <Link
                        href={`/articles/${a.id}`}
                        className="touch-h inline-flex items-center gap-1 rounded border border-line bg-surface/60 px-2.5 py-1 text-xs font-medium text-ink-dim transition-colors hover:border-accent hover:text-accent"
                      >
                        {isReviewStatus(a.status) ? "Review" : "Open"}
                        <ChevronRight className="h-3 w-3" />
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Bar */}
        {filtered.length > 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-surface/20 px-4 py-2.5 text-xs text-ink-faint">
            <div className="flex items-center gap-2">
              <span>Showing {(currentPage - 1) * pageSize + 1}–{Math.min(currentPage * pageSize, filtered.length)} of {filtered.length} articles</span>
              <span className="text-line">|</span>
              <label className="flex items-center gap-1">
                <span>Per page:</span>
                <select
                  aria-label="Articles per page"
                  value={pageSize}
                  onChange={(e) => startTransition(() => { setPageSize(Number(e.target.value)); setPage(1); })}
                  className="touch-h rounded border border-line bg-card px-1.5 py-0.5 text-ink focus:outline-none"
                >
                  <option value={25}>25</option>
                  <option value={50}>50</option>
                  <option value={100}>100</option>
                </select>
              </label>
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                disabled={currentPage <= 1}
                aria-label="Previous page"
                onClick={() => startTransition(() => setPage((p) => Math.max(1, p - 1)))}
                className="touch-target flex h-7 w-7 items-center justify-center rounded border border-line bg-card disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" aria-hidden />
              </button>
              <span className="px-2 font-mono">
                {currentPage} / {totalPages}
              </span>
              <button
                type="button"
                disabled={currentPage >= totalPages}
                aria-label="Next page"
                onClick={() => startTransition(() => setPage((p) => Math.min(totalPages, p + 1)))}
                className="touch-target flex h-7 w-7 items-center justify-center rounded border border-line bg-card disabled:opacity-40"
              >
                <ChevronRight className="h-3.5 w-3.5" aria-hidden />
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
