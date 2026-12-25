import Link from "next/link";
import { engine, engineCached, type ArticleList, type SiteList } from "@/lib/engine";
import { nameOf, siteNames } from "@/lib/site-names";
import { Alert, Empty, PageHeader, Pill, fmtCost, fmtDate } from "@/lib/ui";
import { Check, CheckCircle2, ChevronRight, X as XIcon } from "lucide-react";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { approveArticleAction } from "@/actions/articles";
import { PendingButton } from "@/lib/interactive";
import { REVIEW_STATUSES, sortReviewQueue } from "@/lib/review-queue";
import { reviewBadge } from "@/lib/review";

export const dynamic = "force-dynamic";

type Part = { data: ArticleList | null; error: string | null };

/** One request per waiting status. A failure is reported, never shown as an empty queue. */
async function loadStatus(status: string, site: string): Promise<Part> {
  const qs = new URLSearchParams({ status, limit: "200" });
  if (site) qs.set("site_slug", site);
  try {
    return { data: await engine<ArticleList>(`/articles?${qs}`), error: null };
  } catch (e) {
    return { data: null, error: e instanceof Error ? e.message : String(e) };
  }
}

export default async function ApprovalsPage({
  searchParams,
}: {
  searchParams: Promise<{ site?: string; err?: string }>;
}) {
  const { site = "", err = "" } = await searchParams;

  const [parts, sites] = await Promise.all([
    Promise.all(REVIEW_STATUSES.map((status) => loadStatus(status, site))),
    engineCached<SiteList>("/sites", 5_000).catch(() => null),
  ]);
  const names = siteNames(sites?.sites ?? []);
  const siteName = nameOf(names, site);
  const failed = parts.filter((p) => p.error != null);
  const failedMessage = failed.find((p) => p.error)?.error ?? "";
  const allFailed = failed.length === parts.length;
  const anyLoaded = !allFailed;

  const queue = sortReviewQueue(parts.flatMap((p) => p.data?.articles ?? []));
  const needsReview = queue.filter((a) => a.status === "needs_review").length;

  /** `settled`: a review of the text as it is now. Other scores are shown without a colour that would vouch for them. */
  const scoreBadge = (score: number | null | undefined, settled: boolean) => {
    if (score == null || !Number.isFinite(score)) {
      return (
        <span className="text-[11px] font-mono text-ink-faint" title="No eval recorded for this run">
          Not scored
        </span>
      );
    }
    const n = Math.round(score);
    if (!settled) {
      return <span className="font-mono text-xs text-ink-dim">{n}/100</span>;
    }
    if (n >= 90) {
      return (
        <Badge variant="success" dot className="font-mono font-semibold">
          {n}/100
        </Badge>
      );
    }
    if (n >= 75) {
      return (
        <Badge variant="warning" dot className="font-mono font-semibold">
          {n}/100
        </Badge>
      );
    }
    return (
      <Badge variant="destructive" dot className="font-mono font-semibold">
        {n}/100
      </Badge>
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Review"
        sub={
          anyLoaded
            ? `${queue.length} article${queue.length === 1 ? "" : "s"} waiting for your decision${
                site ? ` on ${siteName}` : " across all sites"
              }${needsReview ? `, ${needsReview} flagged for changes` : ""}. Read each one, then approve it. Approved articles move to Publish.`
            : "Drafts waiting for your decision before they can be published."
        }
        right={
          <Link
            href="/publish"
            className="touch-h inline-flex items-center gap-1 text-xs font-semibold text-accent transition-colors hover:underline"
          >
            <span>Go to Publish</span>
            <ChevronRight className="h-3.5 w-3.5" />
          </Link>
        }
      />

      {err ? <Alert tone="error">{err}</Alert> : null}
      {allFailed ? (
        <Alert tone="error">
          Could not load drafts for review: {failedMessage}. Reload the page to try again.
        </Alert>
      ) : failed.length > 0 ? (
        <Alert tone="warn">
          Part of the list did not load ({failedMessage}), so it may be incomplete. Reload the page to try again.
        </Alert>
      ) : null}

      {!anyLoaded ? null : queue.length === 0 && failed.length === 0 ? (
        <Empty
          icon={CheckCircle2}
          title={site ? `Nothing to review on ${siteName}` : "Nothing to review"}
          hint="New drafts appear here as soon as they are written and need your decision."
          cta={{ href: "/articles", label: "Open Articles" }}
        />
      ) : queue.length === 0 ? null : (
        <div className="space-y-4">
          {site ? (
            <div className="flex items-center justify-between text-xs text-ink-faint">
              <p>
                Showing drafts waiting for review on <span className="font-medium text-ink">{siteName}</span>
              </p>
              <Link href="/approvals?site=" className="touch-h inline-flex items-center text-accent hover:underline">
                Show all sites
              </Link>
            </div>
          ) : null}

          <Card className="overflow-hidden">
            <div className="stack-table overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-[380px]">Article</TableHead>
                    <TableHead>Site</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-center">Quality</TableHead>
                    <TableHead>Waiting since</TableHead>
                    <TableHead className="hidden text-right 2xl:table-cell">Cost</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {queue.map((a) => (
                    <TableRow key={a.id} className="group">
                      <TableCell className="max-w-sm">
                        <Link
                          href={`/articles/${a.id}`}
                          className="touch-h block font-semibold leading-snug text-ink transition-colors hover:text-accent"
                        >
                          {a.title || `#${a.id}`}
                        </Link>
                        <p className="mt-0.5 truncate text-[11px] text-ink-faint" title={a.summary || a.slug}>
                          {a.summary || a.slug}
                        </p>
                      </TableCell>

                      <TableCell className="font-mono text-xs text-ink-dim whitespace-nowrap">
                        <Badge variant="outline" className="text-[10px]">
                          {nameOf(names, a.site_slug)}
                        </Badge>
                      </TableCell>

                      <TableCell className="whitespace-nowrap">
                        <Pill status={a.status} />
                      </TableCell>

                      <TableCell className="text-center whitespace-nowrap max-sm:hidden">
                        {scoreBadge(a.quality, !a.review || a.review.state === "current")}
                        <span className="mt-0.5 block text-[11px] text-ink-dim">
                          {reviewBadge(a.review) || (a.quality != null ? "Writer's own score" : "")}
                        </span>
                      </TableCell>

                      <TableCell className="text-xs text-ink-faint whitespace-nowrap">
                        {fmtDate(a.created_at)}
                      </TableCell>

                      <TableCell className="hidden text-right font-mono text-xs text-ink-dim 2xl:table-cell whitespace-nowrap">
                        {fmtCost(a.cost_usd)}
                      </TableCell>

                      <TableCell className="text-right whitespace-nowrap">
                        <div className="flex items-center justify-end gap-1.5">
                          <Link
                            href={`/articles/${a.id}`}
                            className="touch-h inline-flex items-center gap-1 rounded-lg bg-accent px-2.5 py-1 text-xs font-semibold text-white transition-all hover:brightness-110"
                          >
                            <span>Read and decide</span>
                            <ChevronRight className="h-3 w-3" aria-hidden />
                          </Link>

                          <form action={approveArticleAction}>
                            <input type="hidden" name="id" value={a.id} />
                            <input type="hidden" name="approved" value="1" />
                            <input type="hidden" name="from" value="/approvals" />
                            <PendingButton
                              title="Approve without opening it"
                              pendingLabel="…"
                              className="touch-h inline-flex items-center gap-1 rounded-lg border border-line bg-surface-container px-2 py-1 text-xs font-medium text-ink hover:bg-surface-high transition-all active:scale-[0.98] cursor-pointer"
                              leftIcon={<Check className="h-3.5 w-3.5" />}
                            >
                              <span>Approve</span>
                            </PendingButton>
                          </form>

                          <form action={approveArticleAction}>
                            <input type="hidden" name="id" value={a.id} />
                            <input type="hidden" name="approved" value="0" />
                            <input type="hidden" name="from" value="/approvals" />
                            <input type="hidden" name="note" value="Rejected from approvals queue" />
                            <PendingButton
                              title="Send back for changes"
                              pendingLabel="…"
                              confirmTitle="Send draft back"
                              confirmMessage={`Send "${a.title || `#${a.id}`}" back for changes? It will be flagged for review with quality notes.`}
                              confirmButtonLabel="Send back"
                              confirmVariant="danger"
                              className="touch-h inline-flex items-center gap-1 rounded-lg bg-surface-container hover:bg-rose-500/10 hover:text-rose-400 hover:border-rose-500/30 text-secondary border border-line px-2 py-1 text-xs font-medium transition-all active:scale-[0.98] cursor-pointer"
                              leftIcon={<XIcon className="h-3 w-3" />}
                            >
                              <span>Send back</span>
                            </PendingButton>
                          </form>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
