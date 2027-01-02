import Link from "next/link";
import { engineView, engineCached, type ArticleList, type SiteList } from "@/lib/engine";
import { nameOf, siteNames } from "@/lib/site-names";
import { Alert, Empty, PageHeader } from "@/lib/ui";
import { CheckCircle2, ChevronRight } from "lucide-react";
import { currentInstance } from "@/lib/instances";
import { currentUser } from "@/lib/session";
import { roleAllows } from "@/lib/users";
import { REVIEW_STATUSES, sortReviewQueue } from "@/lib/review-queue";
import { ReviewTable } from "./table";

export const dynamic = "force-dynamic";

type Part = { data: ArticleList | null; error: string | null };

/** One request per waiting status. A failure is reported, never shown as an empty queue. */
async function loadStatus(status: string, site: string): Promise<Part> {
  const qs = new URLSearchParams({ status, limit: "200" });
  if (site) qs.set("site_slug", site);
  try {
    return { data: await engineView<ArticleList>(`/articles?${qs}`), error: null };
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

  const [parts, sites, user, instance] = await Promise.all([
    Promise.all(REVIEW_STATUSES.map((status) => loadStatus(status, site))),
    engineCached<SiteList>("/sites", 5_000).catch(() => null),
    currentUser(),
    currentInstance(),
  ]);
  const names = siteNames(sites?.sites ?? []);
  const siteName = nameOf(names, site);
  const failed = parts.filter((p) => p.error != null);
  const failedMessage = failed.find((p) => p.error)?.error ?? "";
  const allFailed = failed.length === parts.length;
  const anyLoaded = !allFailed;

  const queue = sortReviewQueue(parts.flatMap((p) => p.data?.articles ?? []));
  const needsReview = queue.filter((a) => a.status === "needs_review").length;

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

      {anyLoaded ? (
        <div className="space-y-4">
          {site && queue.length ? (
            <div className="flex items-center justify-between text-xs text-ink-faint">
              <p>
                Showing drafts waiting for review on <span className="font-medium text-ink">{siteName}</span>
              </p>
              <Link href="/approvals?site=" className="touch-h inline-flex items-center text-accent hover:underline">
                Show all sites
              </Link>
            </div>
          ) : null}
          <ReviewTable
            articles={queue}
            names={names}
            instance={instance.name}
            canEdit={!!user && roleAllows(user.role, "reviewer")}
            canDelete={!!user && roleAllows(user.role, "owner")}
            empty={
              failed.length ? null : (
                <Empty
                  icon={CheckCircle2}
                  title={site ? `Nothing to review on ${siteName}` : "Nothing to review"}
                  hint="New drafts appear here as soon as they are written and need your decision."
                  cta={{ href: "/articles", label: "Open Articles" }}
                />
              )
            }
          />
        </div>
      ) : null}
    </div>
  );
}
