import Link from "next/link";
import { engineView, type ArticleList, type LogsView, type SiteList } from "@/lib/engine";
import { Alert, Empty, PageHeader, Pill, fmtCost, fmtDate, fmtScore } from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";
import { publishArticleAction } from "@/actions/articles";
import { publishChoices } from "../articles/[id]/flow";
import { nameOf, siteNames } from "@/lib/site-names";
import {
  CheckCircle2,
  ChevronRight,
  ExternalLink,
  Eye,
  Send,
  Sparkles,
} from "lucide-react";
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

export const dynamic = "force-dynamic";

export default async function PublishPage({
  searchParams,
}: {
  searchParams: Promise<{ site?: string; err?: string }>;
}) {
  const { site = "", err = "" } = await searchParams;
  let list: ArticleList | null = null;
  let error = "";
  const approvedAt = new Map<number, string>();
  let sites: SiteList["sites"] = [];

  try {
    const siteParam = site ? `?site_slug=${encodeURIComponent(site)}&status=approved&limit=200` : "?status=approved&limit=200";
    const [articles, log, siteList] = await Promise.all([
      engineView<ArticleList>(`/articles${siteParam}`),
      engineView<LogsView>(`/logs?kind=article.approve&limit=200`).catch(() => null),
      engineView<SiteList>(`/sites`).catch(() => null),
    ]);
    list = articles;
    sites = siteList?.sites ?? [];
    for (const row of log?.audit ?? []) {
      if (row.article_id && row.created_at && !approvedAt.has(row.article_id)) {
        approvedAt.set(row.article_id, row.created_at);
      }
    }
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  const queue = (list?.articles ?? [])
    .filter((a) => a.status === "approved")
    .sort(
      (a, b) =>
        (approvedAt.get(a.id) ?? a.created_at ?? "").localeCompare(
          approvedAt.get(b.id) ?? b.created_at ?? "",
        ),
    );

  const names = siteNames(sites);
  const siteName = nameOf(names, site);

  // What the button does follows the site's own setting (live, or a draft in WordPress).
  const choiceFor = (siteId: number) => {
    const s = sites.find((x) => x.id === siteId);
    return publishChoices(s?.site_type ?? "", String(s?.settings?.publish_mode || s?.publish_mode || "")).main;
  };

  const scoreBadge = (score: number | null | undefined) => {
    if (score == null || !Number.isFinite(score)) return <span className="text-ink-faint">—</span>;
    const n = Math.round(score);
    const variant = n >= 90 ? "success" : n >= 75 ? "warning" : "destructive";
    return (
      <Badge variant={variant} dot className="font-mono font-semibold">
        {n}/100
      </Badge>
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Publish"
        sub={
          list
            ? `${queue.length} approved article${queue.length === 1 ? "" : "s"} ready to publish${
                site ? ` on ${siteName}` : " across all sites"
              }. Each button does what the site is set to do.`
            : "Approved articles ready to publish."
        }
        right={
          <Link
            href="/approvals"
            className="touch-h inline-flex items-center gap-1 text-xs font-semibold text-accent transition-colors hover:underline"
          >
            <span>Go to Review</span>
            <ChevronRight className="h-3.5 w-3.5" />
          </Link>
        }
      />

      {err ? <Alert tone="error">{err}</Alert> : null}
      {error ? <Alert tone="error">Can&apos;t reach the service: {error}</Alert> : null}

      {!list ? null : queue.length === 0 ? (
        <Empty
          icon={CheckCircle2}
          title={site ? `Nothing to publish on ${siteName}` : "Nothing to publish"}
          hint="Approved articles show up here, ready to publish. Approve drafts on Review to add them."
          cta={{ href: "/approvals", label: "Go to Review" }}
        />
      ) : (
        <div className="space-y-4">
          {site ? (
            <div className="flex items-center justify-between text-xs text-ink-faint">
              <p>
                Showing approved posts for <span className="font-medium text-ink">{siteName}</span>
              </p>
              <Link href="/publish?site=" className="touch-h inline-flex items-center text-accent hover:underline">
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
                    <TableHead>Approved on</TableHead>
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
                        {scoreBadge(a.quality)}
                      </TableCell>

                      <TableCell className="text-xs text-ink-faint whitespace-nowrap">
                        {fmtDate(approvedAt.get(a.id) ?? a.created_at ?? null)}
                      </TableCell>

                      <TableCell className="hidden text-right font-mono text-xs text-ink-dim 2xl:table-cell whitespace-nowrap">
                        {fmtCost(a.cost_usd)}
                      </TableCell>

                      <TableCell className="text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            href={`/articles/${a.id}`}
                            className="touch-h inline-flex items-center gap-1 rounded-xl border border-line bg-card px-2.5 py-1 text-xs font-medium text-ink-dim shadow-xs transition-colors hover:bg-surface hover:text-ink"
                          >
                            <Eye className="h-3 w-3" />
                            <span>Preview</span>
                          </Link>
                          <form action={publishArticleAction} className="inline-flex">
                            <input type="hidden" name="id" value={a.id} />
                            <input type="hidden" name="mode" value={choiceFor(a.site_id).mode} />
                            <input type="hidden" name="from" value="/publish" />
                            <PendingButton
                              className="touch-h inline-flex items-center justify-center gap-1.5 rounded-xl bg-primary-container px-3 py-1 text-xs font-semibold text-white shadow-[0_0_12px_rgba(242,100,58,0.25)] transition-all hover:brightness-110 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
                              confirmTitle="Publish article"
                              confirmMessage={choiceFor(a.site_id).confirm}
                              confirmButtonLabel={choiceFor(a.site_id).label}
                              confirmVariant="primary"
                              pendingLabel="Publishing…"
                              leftIcon={<Send className="h-3 w-3" />}
                            >
                              {choiceFor(a.site_id).label}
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
