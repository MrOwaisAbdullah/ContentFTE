import Link from "next/link";
import { addLinksAction, checkPublishedAction, saveAuthorAction } from "@/actions/after";
import { ErrorState } from "@/components/error-state";
import { engineView, engineCached, type AfterPublishing, type SiteList } from "@/lib/engine";
import { PendingButton } from "@/lib/interactive";
import { currentUser } from "@/lib/session";
import { BTN_GHOST, BTN_PRIMARY, PageHeader, SectionCard } from "@/lib/ui";
import { roleAllows } from "@/lib/users";

export const dynamic = "force-dynamic";

const FIELD = "touch-h mt-1 w-full rounded-md border border-line bg-page px-3 py-2 text-sm text-ink focus:border-accent";
const LINK = "break-all text-accent hover:underline";

export default async function AfterPublishingPage({ searchParams }: { searchParams: Promise<{ site?: string }> }) {
  const { site = "" } = await searchParams;
  let slug = site;
  let sites: SiteList = { sites: [], count: 0 };
  let data: AfterPublishing | null = null;
  let error = "";
  const user = await currentUser();
  try {
    sites = await engineCached<SiteList>("/sites", 5_000);
    if (!slug && sites.sites.length === 1) slug = sites.sites[0].slug;
    if (slug) data = await engineView<AfterPublishing>(`/sites/${encodeURIComponent(slug)}/after-publishing`);
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }
  const canCheck = !!user && roleAllows(user.role, "reviewer");
  const owner = !!user && roleAllows(user.role, "owner");

  const problems = (title: string, help: string, rows: { id: number; title: string; url: string; note: string }[]) =>
    rows.length ? (
      <SectionCard title={`${title} (${rows.length})`}>
        <p className="text-sm text-ink-dim">{help}</p>
        <ul className="mt-2 divide-y divide-line/60">
          {rows.map((r) => (
            <li key={r.id} className="py-2 text-sm">
              <Link href={`/articles/${r.id}`} className="font-medium text-ink hover:text-accent">{r.title}</Link>
              <span className="block text-xs text-ink-dim">
                <a href={r.url} target="_blank" rel="noreferrer" className={LINK}>{r.url}</a>
                {r.note ? ` · ${r.note}` : ""}
              </span>
            </li>
          ))}
        </ul>
      </SectionCard>
    ) : null;

  return (
    <div className="w-full min-w-0 max-w-full space-y-6">
      <PageHeader title="After publishing" sub="Your published pages, looked at once a week: still there, in Google, and linked to each other." />
      {error ? <ErrorState message={error} /> : null}

      {sites.sites.length > 1 ? (
        <nav aria-label="Site" className="flex flex-wrap gap-2">
          {sites.sites.map((s) => (
            <Link
              key={s.slug}
              href={`/after-publishing?site=${encodeURIComponent(s.slug)}`}
              aria-current={slug === s.slug ? "page" : undefined}
              className={`touch-h inline-flex items-center rounded-lg border px-3 py-1.5 text-xs transition-colors ${slug === s.slug ? "border-accent bg-accent text-white" : "border-line bg-card text-ink hover:border-accent"}`}
            >
              {s.name || s.slug}
            </Link>
          ))}
        </nav>
      ) : null}

      {data ? (
        <>
          <SectionCard title="The last check">
            <p className="text-sm text-ink">
              {data.checked_at ? `${new Date(data.checked_at).toLocaleDateString("en-GB", { day: "numeric", month: "long" })}, ` : "Not checked yet. "}
              {data.published} published {data.published === 1 ? "page" : "pages"}.
              {data.checked_at && !data.missing.length && !data.not_indexed.length && !data.falling.length ? " Nothing needs you." : ""}
            </p>
            {data.notes.map((n) => (
              <p key={n} className="mt-1 text-xs text-ink-dim">{n}</p>
            ))}
            {canCheck ? (
              <form action={checkPublishedAction} className="mt-3">
                <input type="hidden" name="site" value={slug} />
                <PendingButton className={`touch-h ${BTN_GHOST}`} pendingLabel="Checking…">Check now</PendingButton>
              </form>
            ) : null}
          </SectionCard>

          {problems("Missing from the site", "Visitors get “not found”. New articles no longer link to these. Restore the page, or delete the article here.",
            data.missing.map((r) => ({ ...r, note: r.code ? `HTTP ${r.code}` : "" })))}
          {problems("Not in Google yet", "Open Search Console, paste the address in the top box and press Request indexing. Google only allows that by hand.",
            data.not_indexed.map((r) => ({ ...r, note: r.coverage })))}
          {problems("Losing visitors", "Open one and press Rewrite to bring it up to date.", data.falling.map((r) => ({ ...r, note: r.why })))}

          <SectionCard title={`Links to add (${data.links.length})`}>
            {data.links.length ? (
              <form action={addLinksAction}>
                <input type="hidden" name="site" value={slug} />
                <p className="text-sm text-ink-dim">
                  These words are already in an older post. Adding the link changes the published page{owner ? "." : ", so only the owner can do it."}
                </p>
                <ul className="mt-2 divide-y divide-line/60">
                  {data.links.map((l) => (
                    <li key={`${l.source_id}:${l.target_id}`} className="flex flex-wrap items-start justify-between gap-2 py-3">
                      <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-3">
                        {owner ? <input type="checkbox" name="link" value={`${l.source_id}:${l.target_id}`} className="mt-1 h-4 w-4 shrink-0 accent-accent" /> : null}
                        <span className="min-w-0 break-words text-sm text-ink">
                          In <strong className="font-medium">{l.source_title}</strong>, link “{l.phrase}” to <strong className="font-medium">{l.target_title}</strong>
                          <span className="block text-xs text-ink-dim">…{l.context}…</span>
                        </span>
                      </label>
                      {owner ? (
                        <PendingButton
                          name="link"
                          value={`${l.source_id}:${l.target_id}`}
                          className={`touch-h ${BTN_GHOST}`}
                          pendingLabel="Adding…"
                          aria-label={`Add the link in ${l.source_title}`}
                        >
                          Add
                        </PendingButton>
                      ) : null}
                    </li>
                  ))}
                </ul>
                {owner && data.links.length > 1 ? (
                  <PendingButton className={`touch-h mt-2 ${BTN_PRIMARY}`} pendingLabel="Adding…">Add the ticked links</PendingButton>
                ) : null}
              </form>
            ) : (
              <p className="text-sm text-ink-dim">None. A suggestion appears when an older post already uses the words another post is about.</p>
            )}
          </SectionCard>

          <SectionCard title="Who writes here">
            <p className="text-sm text-ink-dim">
              {data.author ? "Readers and Google are told who wrote each post." : "No author is saved, so your posts name nobody. Add a real person."}
            </p>
            {owner ? (
              <form action={saveAuthorAction} className="mt-3 grid gap-3 sm:grid-cols-3">
                <input type="hidden" name="site" value={slug} />
                <label className="text-sm text-ink">
                  Name
                  <input name="name" required maxLength={120} defaultValue={data.author?.name ?? ""} className={FIELD} />
                </label>
                <label className="text-sm text-ink">
                  Page about them
                  <input name="url" type="url" maxLength={300} defaultValue={data.author?.url ?? ""} className={FIELD} />
                </label>
                <label className="text-sm text-ink">
                  Job title
                  <input name="job_title" maxLength={120} defaultValue={data.author?.job_title ?? ""} className={FIELD} />
                </label>
                <div className="sm:col-span-3">
                  <PendingButton className={`touch-h ${BTN_GHOST}`} pendingLabel="Saving…">Save author</PendingButton>
                </div>
              </form>
            ) : data.author ? (
              <p className="mt-2 text-sm text-ink">{data.author.name}</p>
            ) : null}
          </SectionCard>
        </>
      ) : !error && sites.sites.length > 1 ? (
        <p className="text-sm text-ink-dim">Choose a site above.</p>
      ) : null}
    </div>
  );
}
