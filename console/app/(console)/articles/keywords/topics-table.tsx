"use client";

/* The site's topics: what each one is worth and why, and every decision about it, for one row or for many. */
import { Fragment, useMemo, useState, type ReactNode } from "react";
import { Check, ChevronDown, ChevronsUp, Clock, FilePlus, Pencil, Trash2, XCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { createArticleAction, prioritizeKeywordAction } from "@/actions/articles";
import { decideTopicsAction, deleteTopicsAction, editTopicAction } from "@/actions/manage";
import { BulkBar, PhoneWords, ROW_BUTTON, RowAction, Tick, TickPage, useBulk, type BulkAction, type BulkRow } from "@/components/bulk-bar";
import type { QueueRow } from "@/lib/engine";
import { PendingButton } from "@/lib/interactive";
import { isOpenTopic, SCORE_PARTS, topicStatus } from "@/lib/topic-status";
import { BTN_GHOST, BTN_PRIMARY, Pill } from "@/lib/ui";

interface TopicRow extends BulkRow {
  status: string;
}

const NOUN = ["topic", "topics"] as const;
const INTENTS = [
  ["informational", "They want to learn"],
  ["commercial", "They are comparing before they buy"],
  ["transactional", "They want to buy or book"],
  ["local", "They look for something nearby"],
  ["navigational", "They look for one certain site"],
] as const;
const FIELD = "mt-1 w-full rounded-md border border-line bg-page px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent";

function topicActions(instance: string, site: string, canDelete: boolean): Record<"approve" | "later" | "reject" | "remove", BulkAction<TopicRow>> {
  return {
    approve: {
      key: "approve",
      label: "Approve",
      icon: Check,
      tone: "primary",
      done: "approved",
      can: (r) => r.status === "researched" || r.status === "retired",
      ask: () => null,
      run: (ids) => decideTopicsAction(instance, site, ids, "approve"),
    },
    later: {
      key: "later",
      label: "Not now",
      icon: Clock,
      done: "put back to wait for you",
      can: (r) => r.status === "approved" || r.status === "queued",
      ask: () => null,
      run: (ids) => decideTopicsAction(instance, site, ids, "later"),
    },
    reject: {
      key: "reject",
      label: "Reject",
      icon: XCircle,
      tone: "danger",
      done: "rejected",
      can: (r) => isOpenTopic(r.status),
      ask: (rows) => ({
        title: rows.length === 1 ? `Reject "${rows[0].label}"?` : `Reject ${rows.length} topics?`,
        text: "They move to Rejected and are not written about. You can approve them again later. Your reason keeps the next research away from topics like these.",
        button: rows.length === 1 ? "Reject it" : `Reject ${rows.length}`,
      }),
      reason: { label: "Why not?", placeholder: "For example: we don't sell this any more" },
      run: (ids, { reason }) => decideTopicsAction(instance, site, ids, "reject", reason),
    },
    remove: {
      key: "delete",
      label: "Delete",
      icon: Trash2,
      tone: "danger",
      done: "deleted",
      can: (r) => canDelete && (isOpenTopic(r.status) || r.status === "retired"),
      ask: (rows) => ({
        title: rows.length === 1 ? `Delete "${rows[0].label}"?` : `Delete ${rows.length} topics?`,
        text: "Its numbers and notes are gone for good. A topic that already has an article is left out. If you simply don't want it, reject it, so research won't suggest it again.",
        button: rows.length === 1 ? "Delete it" : `Delete ${rows.length}`,
      }),
      run: (ids) => deleteTopicsAction(instance, site, ids),
    },
  };
}

function Figure({ text }: { text?: string }) {
  if (!text || text === "unknown") return <span className="text-ink-dim">Unknown</span>;
  const [, value, source] = /^(.*?)(?: \((.*)\))?$/s.exec(text) ?? [];
  return (
    <>
      <span className="text-ink">{value}</span>
      {source ? <span className="text-[11px] text-ink-dim sm:block"> {source}</span> : null}
    </>
  );
}

function Why({ row }: { row: QueueRow }) {
  const ev = row.evidence;
  const parts = Object.entries(ev?.score?.parts ?? {});
  return (
    <div className="grid gap-x-8 gap-y-4 text-xs leading-5 md:grid-cols-2">
      <div>
        <h3 className="font-semibold text-ink">How the score was reached</h3>
        {parts.length ? (
          <dl className="mt-1.5 space-y-1.5">
            {parts.map(([name, part]) => (
              <div key={name}>
                <dt className="flex justify-between gap-3 text-ink">
                  <span>{SCORE_PARTS[name] ?? name}</span>
                  <span className="shrink-0 font-mono">{part.points}/20</span>
                </dt>
                <dd className="break-words text-ink-dim">{part.basis === "unknown" ? "Nobody has checked this yet" : part.reason}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="mt-1.5 text-ink-dim">Not scored yet. Press Research, or let a connected assistant look into it.</p>
        )}
      </div>
      <div className="space-y-3">
        {ev?.reason ? (
          <div>
            <h3 className="font-semibold text-ink">Why this topic</h3>
            <p className="mt-1 break-words text-ink-dim">
              {ev.reason}
              {ev.by ? ` (${ev.by})` : ""}
            </p>
          </div>
        ) : null}
        {row.decision?.reason ? (
          <div>
            <h3 className="font-semibold text-ink">{row.decision.decision === "article_rejected" ? "Its article was rejected" : "Your decision"}</h3>
            <p className="mt-1 break-words text-ink-dim">{row.decision.reason}</p>
          </div>
        ) : null}
        <div>
          <h3 className="font-semibold text-ink">What was seen</h3>
          {ev?.proof?.length ? (
            <ul className="mt-1 space-y-1">
              {ev.proof.map((p, i) => (
                <li key={i} className="break-words text-ink-dim">
                  {p.what}{" "}
                  {p.url ? (
                    <a href={p.url} target="_blank" rel="noopener noreferrer nofollow" className="text-accent underline underline-offset-2">
                      Open the page
                    </a>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-ink-dim">Nothing saved yet.</p>
          )}
          {ev?.page_type && ev.page_type.verdict !== "unknown" ? <p className="mt-1 text-ink-dim">On Google: {ev.page_type.reason}.</p> : null}
        </div>
      </div>
    </div>
  );
}

function EditTopic({ row, instance, onClose }: { row: QueueRow; instance: string; onClose: () => void }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const id = `topic-${row.id}`;
  return (
    <form
      className="grid gap-3 text-xs md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]"
      onSubmit={async (e) => {
        e.preventDefault();
        if (saving) return;
        const f = new FormData(e.currentTarget);
        setSaving(true);
        setError("");
        const res = await editTopicAction(instance, row.id, {
          keyword: String(f.get("keyword") ?? ""),
          intent: String(f.get("intent") ?? ""),
          reason: String(f.get("reason") ?? ""),
        }).catch(() => ({ ok: false as const, error: "The engine did not answer." }));
        setSaving(false);
        if (!res.ok) return setError(res.error);
        onClose();
        router.refresh();
      }}
    >
      <div>
        <label htmlFor={`${id}-keyword`} className="font-medium text-ink">Topic</label>
        <input id={`${id}-keyword`} name="keyword" required minLength={2} maxLength={200} defaultValue={row.keyword} autoFocus className={FIELD} />
      </div>
      <div>
        <label htmlFor={`${id}-intent`} className="font-medium text-ink">What people want</label>
        <select id={`${id}-intent`} name="intent" defaultValue={row.intent || "informational"} className={FIELD}>
          {INTENTS.map(([value, words]) => (
            <option key={value} value={value}>{words}</option>
          ))}
        </select>
      </div>
      <div className="md:col-span-2">
        <label htmlFor={`${id}-reason`} className="font-medium text-ink">Why this topic</label>
        <textarea id={`${id}-reason`} name="reason" rows={2} maxLength={600} defaultValue={row.evidence?.reason ?? ""} placeholder="Who asks for this, and what could you add from your own work?" className={FIELD} />
      </div>
      {error ? <p role="alert" className="text-rose-700 md:col-span-2 dark:text-rose-300">{error}</p> : null}
      <div className="flex gap-2 md:col-span-2">
        <button type="submit" disabled={saving} aria-busy={saving || undefined} className={`touch-h ${BTN_PRIMARY}`}>{saving ? "Saving…" : "Save"}</button>
        <button type="button" onClick={onClose} className={`touch-h ${BTN_GHOST}`}>Cancel</button>
      </div>
    </form>
  );
}

export function TopicsTable({ rows: topics, site, instance, canEdit, canDelete, empty }: {
  rows: QueueRow[];
  site: string;
  instance: string;
  canEdit: boolean;
  canDelete: boolean;
  /** Shown in place of the list when it has no rows; the answer about the last ones stays on screen below it. */
  empty: ReactNode;
}) {
  const rows = useMemo<TopicRow[]>(() => topics.map((t) => ({ id: t.id, label: t.keyword, status: t.status })), [topics]);
  const bulk = useBulk(rows);
  const act = useMemo(() => topicActions(instance, site, canDelete), [instance, site, canDelete]);
  const [open, setOpen] = useState<{ id: number; what: "why" | "edit" } | null>(null);
  const show = (id: number, what: "why" | "edit") => setOpen((o) => (o?.id === id && o.what === what ? null : { id, what }));

  return (
    <>
      {canEdit && rows.length ? (
        <div className="sm:hidden">
          <TickPage bulk={bulk} page={rows} text="Choose everything in this list" />
        </div>
      ) : null}
      {rows.length ? null : empty}
      <div className={rows.length ? "overflow-hidden rounded-lg border border-line bg-card" : "hidden"}>
        <div className="stack-table overflow-x-auto">
          <table className="w-full text-left text-xs sm:min-w-[860px]">
            <thead className="border-b border-line bg-surface/30 font-semibold text-ink-faint">
              <tr>
                {canEdit ? <th className="w-10 py-3 pl-4 pr-0"><TickPage bulk={bulk} page={rows} /></th> : null}
                <th className="px-4 py-3">Topic</th>
                <th className="px-3 py-3">Score</th>
                <th className="px-3 py-3">Searches a month</th>
                <th className="px-3 py-3">Difficulty</th>
                <th className="px-3 py-3">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line/50">
              {topics.map((t, i) => {
                const score = t.evidence?.score?.total;
                const opened = open?.id === t.id ? open.what : "";
                return (
                  <Fragment key={t.id}>
                    <tr className={`transition-colors ${bulk.picked.has(t.id) ? "bg-accent/5" : "hover:bg-surface/40"}`}>
                      {canEdit ? (
                        <td className="tick-cell w-10 py-3 pl-4 pr-0">
                          <Tick label={`Choose ${t.keyword}`} checked={bulk.picked.has(t.id)} disabled={bulk.busy} onChange={() => bulk.toggle(t.id)} />
                        </td>
                      ) : null}
                      <td className="max-w-sm px-4 py-3">
                        <span className="block break-words text-[13px] font-medium leading-snug text-ink">{t.keyword}</span>
                        {t.pinned ? <span className="mt-0.5 block text-[11px] text-accent">You put this one first</span> : null}
                        {t.subject && t.subject !== t.keyword ? <span className="mt-0.5 block text-[11px] text-ink-dim">{t.subject}</span> : null}
                      </td>
                      <td className="px-3 py-3">
                        <button
                          type="button"
                          onClick={() => show(t.id, "why")}
                          aria-expanded={opened === "why"}
                          className="touch-h inline-flex items-center gap-1 whitespace-nowrap rounded font-mono text-ink-dim hover:text-accent"
                        >
                          {score != null ? <span className="font-semibold text-ink">{score}/100</span> : "No score"}
                          <span className="font-sans">Why</span>
                          <ChevronDown aria-hidden className={`h-3 w-3 transition-transform motion-reduce:transition-none ${opened === "why" ? "rotate-180" : ""}`} />
                        </button>
                      </td>
                      <td className="max-w-44 px-3 py-3 leading-snug"><span className="text-ink-faint sm:hidden">Searches: </span><Figure text={t.evidence?.volume} /></td>
                      <td className="max-w-44 px-3 py-3 leading-snug"><span className="text-ink-faint sm:hidden">Difficulty: </span><Figure text={t.evidence?.difficulty} /></td>
                      <td className="whitespace-nowrap px-3 py-3"><Pill status={t.status} label={topicStatus(t.status)} /></td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">
                        {canEdit ? (
                          <div className="flex items-center justify-end gap-1.5 sm:gap-0.5">
                            <RowAction bulk={bulk} action={act.approve} row={rows[i]} />
                            {isOpenTopic(t.status) ? (
                              <>
                                <form action={createArticleAction} className="inline-flex">
                                  <input type="hidden" name="keyword" value={t.keyword} />
                                  <input type="hidden" name="site" value={site} />
                                  <input type="hidden" name="instant" value="1" />
                                  <PendingButton
                                    className={`${ROW_BUTTON} hover:border-line hover:text-accent`}
                                    title="Write it now"
                                    aria-label={`Write it now: ${t.keyword}`}
                                    pendingLabel=""
                                    confirmTitle="Write this article now?"
                                    confirmMessage={`"${t.keyword}" is written in the next few minutes. It uses AI credits. You read it before anything is published.`}
                                    confirmButtonLabel="Write it"
                                    leftIcon={<FilePlus className="h-3.5 w-3.5" aria-hidden />}
                                  >
                                    <PhoneWords>Write now</PhoneWords>
                                  </PendingButton>
                                </form>
                                <form action={prioritizeKeywordAction} className="inline-flex">
                                  <input type="hidden" name="id" value={String(t.id)} />
                                  <input type="hidden" name="site" value={site} />
                                  <PendingButton className={`${ROW_BUTTON} hover:border-line hover:text-accent`} title="Put it first" aria-label={`Put it first: ${t.keyword}`} pendingLabel="" leftIcon={<ChevronsUp className="h-3.5 w-3.5" aria-hidden />}>
                                    <PhoneWords>Put first</PhoneWords>
                                  </PendingButton>
                                </form>
                              </>
                            ) : null}
                            <button type="button" onClick={() => show(t.id, "edit")} aria-expanded={opened === "edit"} aria-label={`Edit: ${t.keyword}`} title="Edit" className={`${ROW_BUTTON} hover:border-line hover:text-accent`}>
                              <Pencil className="h-3.5 w-3.5" aria-hidden />
                              <PhoneWords>Edit</PhoneWords>
                            </button>
                            <RowAction bulk={bulk} action={act.reject} row={rows[i]} />
                            <RowAction bulk={bulk} action={act.remove} row={rows[i]} />
                          </div>
                        ) : null}
                      </td>
                    </tr>
                    {opened ? (
                      <tr className="bg-surface/30">
                        <td colSpan={canEdit ? 7 : 6} className="px-4 py-4 sm:pl-14">
                          {opened === "edit" ? <EditTopic row={t} instance={instance} onClose={() => setOpen(null)} /> : <Why row={t} />}
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
      {canEdit ? <BulkBar bulk={bulk} noun={NOUN} actions={[act.approve, act.later, act.reject, act.remove]} /> : null}
    </>
  );
}
