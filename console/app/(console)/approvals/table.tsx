"use client";

import { useMemo, type ReactNode } from "react";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { articleActions, ARTICLE_NOUN, type ArticleRow } from "@/components/article-actions";
import { BulkBar, RowAction, Tick, TickPage, useBulk } from "@/components/bulk-bar";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { ArticleListItem } from "@/lib/engine";
import { reviewBadge } from "@/lib/review";
import { nameOf, type SiteNames } from "@/lib/site-names";
import { Pill, fmtCost, fmtDate } from "@/lib/ui";

/** `settled`: a review of the text as it is now. Other scores are shown without a colour that would vouch for them. */
function Score({ score, settled }: { score: number | null | undefined; settled: boolean }) {
  if (score == null || !Number.isFinite(score)) return <span className="font-mono text-[11px] text-ink-faint">Not scored</span>;
  const n = Math.round(score);
  if (!settled) return <span className="font-mono text-xs text-ink-dim">{n}/100</span>;
  return (
    <Badge variant={n >= 90 ? "success" : n >= 75 ? "warning" : "destructive"} dot className="font-mono font-semibold">
      {n}/100
    </Badge>
  );
}

export function ReviewTable({ articles, names, instance, canEdit, canDelete, empty }: {
  articles: ArticleListItem[];
  names: SiteNames;
  instance: string;
  canEdit: boolean;
  canDelete: boolean;
  /** Shown when nothing waits; the answer about the last decision stays on screen below it. */
  empty: ReactNode;
}) {
  const rows = useMemo<ArticleRow[]>(() => articles.map((a) => ({ id: a.id, label: a.title || `#${a.id}`, status: a.status })), [articles]);
  const bulk = useBulk(rows);
  const act = useMemo(() => articleActions(instance, canDelete), [instance, canDelete]);
  // A site column says nothing when every row is the same site, and the row's buttons need the room.
  const manySites = useMemo(() => new Set(articles.map((a) => a.site_slug)).size > 1, [articles]);

  return (
    <>
      {canEdit && rows.length ? (
        <div className="sm:hidden">
          <TickPage bulk={bulk} page={rows} text="Choose all of them" />
        </div>
      ) : null}
      {rows.length ? null : empty}
      <Card className={rows.length ? "overflow-hidden" : "hidden"}>
        <div className="stack-table overflow-x-auto">
          <Table className="[&_td:not(.tick-cell)]:px-3 [&_th]:px-3">
            <TableHeader>
              <TableRow>
                {canEdit ? (
                  <TableHead className="w-10 pr-0">
                    <TickPage bulk={bulk} page={rows} />
                  </TableHead>
                ) : null}
                <TableHead>Article</TableHead>
                {manySites ? <TableHead>Site</TableHead> : null}
                <TableHead>Status</TableHead>
                <TableHead className="text-center">Quality</TableHead>
                <TableHead>Waiting since</TableHead>
                <TableHead className="hidden text-right 2xl:table-cell">Cost</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {articles.map((a, i) => (
                <TableRow key={a.id} className={bulk.picked.has(a.id) ? "bg-accent/5" : ""}>
                  {canEdit ? (
                    <TableCell className="tick-cell w-10 pr-0">
                      <Tick label={`Choose ${rows[i].label}`} checked={bulk.picked.has(a.id)} disabled={bulk.busy} onChange={() => bulk.toggle(a.id)} />
                    </TableCell>
                  ) : null}
                  <TableCell className="max-w-sm">
                    <Link href={`/articles/${a.id}`} className="touch-h block font-semibold leading-snug text-ink transition-colors hover:text-accent">
                      {rows[i].label}
                    </Link>
                    <p className="mt-0.5 truncate text-[11px] text-ink-faint" title={a.summary || a.slug}>
                      {a.summary || a.slug}
                    </p>
                  </TableCell>
                  {manySites ? (
                    <TableCell className="whitespace-nowrap">
                      <Badge variant="outline" className="font-mono text-[10px]">
                        {nameOf(names, a.site_slug)}
                      </Badge>
                    </TableCell>
                  ) : null}
                  <TableCell className="whitespace-nowrap">
                    <Pill status={a.status} />
                  </TableCell>
                  <TableCell className="whitespace-nowrap text-center max-sm:hidden">
                    <Score score={a.quality} settled={!a.review || a.review.state === "current"} />
                    <span className="mt-0.5 block text-[11px] text-ink-dim">
                      {reviewBadge(a.review) || (a.quality != null ? "Writer's own score" : "")}
                    </span>
                  </TableCell>
                  <TableCell className="whitespace-nowrap text-xs text-ink-faint">{fmtDate(a.created_at)}</TableCell>
                  <TableCell className="hidden whitespace-nowrap text-right font-mono text-xs text-ink-dim 2xl:table-cell">
                    {fmtCost(a.cost_usd)}
                  </TableCell>
                  <TableCell className="whitespace-nowrap text-right">
                    <div className="flex items-center justify-end gap-1.5 sm:gap-1">
                      <Link
                        href={`/articles/${a.id}`}
                        className="touch-h inline-flex items-center gap-1 rounded-md bg-accent-strong px-2.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-accent"
                      >
                        Read and decide
                        <ChevronRight className="h-3 w-3" aria-hidden />
                      </Link>
                      {canEdit
                        ? [act.approve, act.sendBack, act.reject].map((action) => (
                            <RowAction key={action.key} bulk={bulk} action={action} row={rows[i]} />
                          ))
                        : null}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </Card>
      {canEdit ? (
        <BulkBar
          bulk={bulk}
          noun={ARTICLE_NOUN}
          hrefOf={(id) => `/articles/${id}`}
          actions={[act.approve, act.sendBack, act.reject, act.remove]}
        />
      ) : null}
    </>
  );
}
