"use client";

/* Hallmark · component: selection bar · genre: modern-minimal · theme: the console's own tokens
 * states: default · hover · focus-visible · active · disabled · loading · error · success
 *
 * One place where a decision about rows is asked, run and reported. A button in a row and the bar for many rows open the
 * same thing, so "delete this one" and "delete these forty" cannot behave differently. */
import { useCallback, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CircleCheck, Loader2, TriangleAlert, X, type LucideIcon } from "lucide-react";
import { BTN_DANGER, BTN_GHOST, BTN_PRIMARY } from "@/lib/ui";
import { explainReasons } from "@/lib/gate-words";
import { count, nameList, outcome, REASON_MAX, REASON_MIN, runInParts, type BulkAnswer } from "@/lib/bulk";

export interface BulkRow {
  id: number;
  label: string;
}

export interface BulkAction<R extends BulkRow> {
  key: string;
  label: string;
  icon: LucideIcon;
  tone?: "primary" | "danger";
  /** Past tense, for the outcome: "approved". */
  done: string;
  /** Rows this can be done to. The engine checks again. */
  can: (row: R) => boolean;
  /** How many go in one request. */
  size?: number;
  /** What to ask first; null runs at once. */
  ask: (rows: R[]) => { title: string; text: string; button: string } | null;
  reason?: { label: string; placeholder: string };
  option?: string;
  run: (ids: number[], more: { reason: string; option: boolean }) => Promise<BulkAnswer>;
}

type Step<R extends BulkRow> =
  | { at: "idle" }
  | { at: "asking"; action: BulkAction<R>; rows: R[] }
  | { at: "running"; action: BulkAction<R>; total: number; done: number }
  | { at: "answered"; action: BulkAction<R>; answer: BulkAnswer };

export interface Bulk<R extends BulkRow> {
  picked: ReadonlySet<number>;
  rows: R[];
  step: Step<R>;
  busy: boolean;
  toggle: (id: number) => void;
  setMany: (ids: readonly number[], on: boolean) => void;
  clear: () => void;
  start: (action: BulkAction<R>, rows: R[]) => void;
  confirm: (reason: string, option: boolean) => void;
  cancel: () => void;
}

export function useBulk<R extends BulkRow>(all: readonly R[]): Bulk<R> {
  const router = useRouter();
  const [picked, setPicked] = useState<ReadonlySet<number>>(new Set());
  const [step, setStep] = useState<Step<R>>({ at: "idle" });
  const running = useRef(false);
  const opener = useRef<HTMLElement | null>(null);

  // A row that is gone after a refresh can't stay chosen.
  const rows = useMemo(() => all.filter((r) => picked.has(r.id)), [all, picked]);

  const setMany = useCallback((ids: readonly number[], on: boolean) => {
    setPicked((old) => {
      const next = new Set(old);
      for (const id of ids) {
        if (on) next.add(id);
        else next.delete(id);
      }
      return next;
    });
  }, []);

  const clear = useCallback(() => setPicked(new Set()), []);

  const go = useCallback(
    async (action: BulkAction<R>, targets: R[], reason: string, option: boolean) => {
      if (running.current || !targets.length) return;
      running.current = true;
      const labels = new Map(targets.map((r) => [r.id, r.label]));
      setStep({ at: "running", action, total: targets.length, done: 0 });
      const answer = await runInParts(
        targets.map((r) => r.id),
        action.size ?? 25,
        (ids) => action.run(ids, { reason, option }),
        {
          labelOf: (id) => labels.get(id) ?? `#${id}`,
          onProgress: (done) => setStep({ at: "running", action, total: targets.length, done }),
        },
      );
      running.current = false;
      setStep({ at: "answered", action, answer });
      // What worked is no longer chosen; what did not stays, ready for another decision.
      setMany(answer.results.filter((r) => r.ok).map((r) => r.id), false);
      if (!answer.error) router.refresh();
    },
    [router, setMany],
  );

  return {
    picked,
    rows,
    step,
    busy: step.at === "running",
    setMany,
    toggle: (id) => setMany([id], !picked.has(id)),
    clear,
    start: (action, targets) => {
      if (running.current) return;
      opener.current = document.activeElement as HTMLElement | null;
      if (action.ask(targets) || action.reason) setStep({ at: "asking", action, rows: targets });
      else void go(action, targets, "", false);
    },
    confirm: (reason, option) => {
      if (step.at === "asking") void go(step.action, step.rows, reason, option);
    },
    cancel: () => {
      setStep({ at: "idle" });
      opener.current?.focus?.();
    },
  };
}

/** A tick box with a finger-sized target. */
export function Tick({ label, checked, mixed = false, disabled, onChange }: {
  label: string;
  checked: boolean;
  /** Some, but not all, are chosen. */
  mixed?: boolean;
  disabled?: boolean;
  onChange: () => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = mixed && !checked;
  }, [mixed, checked]);
  // A box ticked before the page was ready shows its tick but told nobody: count it now, once.
  const early = useRef(true);
  useEffect(() => {
    if (early.current && ref.current && ref.current.checked !== checked && !disabled) onChange();
    early.current = false;
  }, [checked, disabled, onChange]);
  return (
    <label className="touch-target -m-2 inline-flex cursor-pointer items-center justify-center p-2">
      <input
        ref={ref}
        type="checkbox"
        aria-label={label}
        checked={checked}
        disabled={disabled}
        onChange={onChange}
        className="h-4 w-4 cursor-pointer accent-accent disabled:cursor-not-allowed"
      />
    </label>
  );
}

/** Choose or drop everything on the page. `text` shows words beside the box, for phones, where a table has no head. */
export function TickPage<R extends BulkRow>({ bulk, page, text }: { bulk: Bulk<R>; page: readonly R[]; text?: string }) {
  const chosen = page.filter((r) => bulk.picked.has(r.id)).length;
  const all = page.length > 0 && chosen === page.length;
  const box = (
    <Tick
      label="Choose everything on this page"
      checked={all}
      mixed={chosen > 0}
      disabled={bulk.busy || !page.length}
      onChange={() => bulk.setMany(page.map((r) => r.id), !all)}
    />
  );
  if (!text) return box;
  return (
    <div className="flex items-center gap-2 text-xs text-ink-dim">
      {box}
      <span aria-hidden>{text}</span>
    </div>
  );
}

/** A small square button in a row that starts one action for that row. */
/** A small icon button in a row. A phone shows no tooltips, so there it carries its word as well. */
export const ROW_BUTTON =
  "touch-target inline-flex h-7 w-7 items-center justify-center rounded border border-transparent text-ink-dim transition-colors active:scale-[0.96] disabled:cursor-not-allowed disabled:opacity-40 max-sm:w-auto max-sm:gap-1.5 max-sm:border-line max-sm:px-2.5";

export function PhoneWords({ children }: { children: string }) {
  return <span className="text-xs font-medium sm:hidden">{children}</span>;
}

export function RowAction<R extends BulkRow>({ bulk, action, row }: { bulk: Bulk<R>; action: BulkAction<R>; row: R }) {
  const Icon = action.icon;
  if (!action.can(row)) return null;
  return (
    <button
      type="button"
      disabled={bulk.busy}
      onClick={() => bulk.start(action, [row])}
      aria-label={`${action.label}: ${row.label}`}
      title={action.label}
      className={`${ROW_BUTTON} ${
        action.tone === "danger"
          ? "hover:border-rose-300 hover:text-rose-700 dark:hover:border-rose-900 dark:hover:text-rose-300"
          : "hover:border-line hover:text-accent"
      }`}
    >
      <Icon className="h-3.5 w-3.5" aria-hidden />
      <PhoneWords>{action.label}</PhoneWords>
    </button>
  );
}

function Ask<R extends BulkRow>({ bulk, action, rows }: { bulk: Bulk<R>; action: BulkAction<R>; rows: R[] }) {
  const id = useId();
  const [reason, setReason] = useState("");
  const [option, setOption] = useState(false);
  const [short, setShort] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const words = action.ask(rows);

  useEffect(() => {
    (field.current ?? button.current)?.focus();
  }, []);

  return (
    <form
      className="space-y-3"
      onKeyDown={(e) => {
        if (e.key === "Escape") bulk.cancel();
      }}
      onSubmit={(e) => {
        e.preventDefault();
        if (action.reason && reason.trim().length < REASON_MIN) {
          setShort(true);
          field.current?.focus();
          return;
        }
        bulk.confirm(reason.trim(), option);
      }}
    >
      <div>
        <h2 className="text-sm font-semibold text-ink">{words?.title}</h2>
        <p className="mt-1 max-w-2xl text-xs leading-5 text-ink-dim">
          {rows.length > 1 ? `${nameList(rows.map((r) => r.label))}. ` : ""}
          {words?.text}
        </p>
      </div>
      {action.reason ? (
        <div>
          <label htmlFor={`${id}-reason`} className="block text-xs font-medium text-ink">
            {action.reason.label}
          </label>
          <textarea
            id={`${id}-reason`}
            ref={field}
            rows={2}
            maxLength={REASON_MAX}
            value={reason}
            onChange={(e) => {
              setReason(e.target.value);
              setShort(false);
            }}
            aria-invalid={short || undefined}
            aria-describedby={short ? `${id}-short` : undefined}
            placeholder={action.reason.placeholder}
            className={`mt-1 w-full max-w-2xl rounded-md border bg-page px-3 py-2 text-sm text-ink placeholder:text-ink-faint ${
              short ? "border-rose-500" : "border-line focus:border-accent"
            }`}
          />
          {short ? (
            <p id={`${id}-short`} className="mt-1 text-xs text-rose-700 dark:text-rose-300">
              Write a few words. The writer reads this.
            </p>
          ) : null}
        </div>
      ) : null}
      {action.option ? (
        <label className="touch-h flex cursor-pointer items-center gap-2 text-xs text-ink">
          <input
            type="checkbox"
            checked={option}
            onChange={(e) => setOption(e.target.checked)}
            className="h-4 w-4 cursor-pointer accent-accent"
          />
          {action.option}
        </label>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <button ref={button} type="submit" className={`touch-h ${action.tone === "danger" ? BTN_DANGER : BTN_PRIMARY}`}>
          {words?.button ?? action.label}
        </button>
        <button type="button" onClick={bulk.cancel} className={`touch-h ${BTN_GHOST}`}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function Answered<R extends BulkRow>({ bulk, action, answer, noun, hrefOf }: {
  bulk: Bulk<R>;
  action: BulkAction<R>;
  answer: BulkAnswer;
  noun: readonly [string, string];
  hrefOf?: (id: number) => string;
}) {
  const left = answer.results.filter((r) => !r.ok);
  const notes = answer.results.filter((r) => r.ok && r.note);
  const good = !answer.error && !left.length;
  const Icon = good ? CircleCheck : TriangleAlert;
  return (
    <div className="space-y-2">
      <div className="flex items-start gap-2">
        <Icon aria-hidden className={`mt-0.5 h-4 w-4 shrink-0 ${good ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600 dark:text-amber-400"}`} />
        <p className="min-w-0 flex-1 text-sm text-ink">{outcome(answer, noun, action.done)}</p>
        <button type="button" onClick={bulk.cancel} aria-label="Close this message" className="touch-target -m-1.5 inline-flex items-center justify-center rounded p-1.5 text-ink-dim hover:text-ink">
          <X className="h-4 w-4" aria-hidden />
        </button>
      </div>
      {left.length || notes.length ? (
        <ul className="max-h-48 space-y-1.5 overflow-y-auto pl-6 text-xs text-ink-dim">
          {[...left, ...notes].map((r, i) => {
            const points = explainReasons(r.blocking ?? []).map((p) => p.title);
            return (
              <li key={`${r.id}-${i}`} className="break-words">
                {hrefOf && r.id ? (
                  <Link href={hrefOf(r.id)} className="font-medium text-ink underline decoration-line underline-offset-2 hover:text-accent">
                    {r.label}
                  </Link>
                ) : (
                  <span className="font-medium text-ink">{r.label}</span>
                )}
                {": "}
                {r.problem || r.note}
                {points.length ? `. ${points.slice(0, 3).join(". ")}${points.length > 3 ? `, and ${points.length - 3} more` : ""}` : ""}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}

export function BulkBar<R extends BulkRow>({ bulk, actions, noun, hrefOf, children }: {
  bulk: Bulk<R>;
  actions: readonly BulkAction<R>[];
  noun: readonly [string, string];
  hrefOf?: (id: number) => string;
  children?: ReactNode;
}) {
  const { step, rows } = bulk;
  if (step.at === "idle" && !rows.length) return null;
  const usable = actions.map((action) => ({ action, fits: rows.filter(action.can) })).filter((u) => u.fits.length);
  return (
    <section
      aria-label={`Chosen ${noun[1]}`}
      className="sticky bottom-3 z-30 rounded-xl border border-line bg-card p-3 shadow-lg sm:p-4"
    >
      <div role="status" aria-live="polite">
        {step.at === "running" ? (
          <p className="flex items-center gap-2 text-sm text-ink">
            <Loader2 className="h-4 w-4 shrink-0 animate-spin text-accent motion-reduce:animate-none" aria-hidden />
            {step.action.label}: {step.done} of {step.total} done. Keep this page open.
          </p>
        ) : step.at === "answered" ? (
          <Answered bulk={bulk} action={step.action} answer={step.answer} noun={noun} hrefOf={hrefOf} />
        ) : null}
      </div>
      {step.at === "asking" ? <Ask key={`${step.action.key}-${step.rows.length}`} bulk={bulk} action={step.action} rows={step.rows} /> : null}
      {(step.at === "idle" || step.at === "answered") && rows.length ? (
        <div className={`flex flex-wrap items-center gap-2 ${step.at === "answered" ? "mt-3 border-t border-line/60 pt-3" : ""}`}>
          <p className="mr-1 text-sm font-medium text-ink max-sm:grow max-sm:basis-[calc(100%-9rem)]">{count(rows.length, noun)} chosen</p>
          {usable.map(({ action, fits }) => {
            const Icon = action.icon;
            return (
              <button
                key={action.key}
                type="button"
                onClick={() => bulk.start(action, fits)}
                className={`touch-h max-sm:order-2 ${action.tone === "danger" ? BTN_DANGER : action.tone === "primary" ? BTN_PRIMARY : BTN_GHOST}`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden />
                {action.label}
                {fits.length < rows.length ? ` ${fits.length} of them` : ""}
              </button>
            );
          })}
          {children}
          <button type="button" onClick={bulk.clear} className={`touch-h ${BTN_GHOST} max-sm:order-1 sm:ml-auto`}>
            Choose none
          </button>
        </div>
      ) : null}
    </section>
  );
}
