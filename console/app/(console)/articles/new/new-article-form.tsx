"use client";

import Link from "next/link";
import { useActionState, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { newArticleAction, parseBriefAction, siteStateAction } from "@/actions/articles";
import type { ParsedBrief } from "@/lib/engine";
import { Alert, BTN_GHOST, BTN_PRIMARY, SectionCard } from "@/lib/ui";
import { PendingButton } from "@/lib/interactive";
import type { AutomationLevel } from "@/lib/automation";
import { approvalPromise } from "../[id]/flow";

export type SiteChoice = { slug: string; name: string; automation: AutomationLevel; live: boolean };

const BRIEF_MAX = 12_000;
const DEBOUNCE_MS = 600;

const FIELD =
  "w-full rounded-md border border-line bg-page px-3 py-2 text-base leading-6 text-ink placeholder:text-ink-faint/70 focus:border-accent sm:text-sm";
const LABEL = "block text-sm font-medium text-ink";
const HELP = "text-xs leading-5 text-ink-dim";

const EXAMPLE = `Topic: How often should an office be deep cleaned
Main keyword: office deep cleaning
Reader: office managers
Goal: ask for a quote
Slug: office-deep-cleaning
Cover: how often, what is included, cost factors
Include: a checklist and 5 FAQs
Internal links: /services, /contact
Rules: simple English, no prices`;

/** Enter in a one-line field must not start a paid writing run by accident. */
function noEnterSubmit(e: KeyboardEvent<HTMLInputElement>) {
  if (e.key === "Enter") e.preventDefault();
}

export function NewArticleForm({
  sites,
  initialSite,
}: {
  sites: SiteChoice[];
  initialSite: string;
}) {
  const [state, formAction] = useActionState(newArticleAction, { error: "", attempt: 0 });
  // Controlled fields: the pasted text stays when saving fails.
  const [site, setSite] = useState(initialSite);
  const [brief, setBrief] = useState("");
  const [keyword, setKeyword] = useState("");
  const [title, setTitle] = useState("");
  const [evidence, setEvidence] = useState("");
  const [clicked, setClicked] = useState<"write" | "save">("write");

  const [parsed, setParsed] = useState<ParsedBrief | null>(null);
  const [parseError, setParseError] = useState("");
  const [reading, setReading] = useState(false);
  const latest = useRef(0);

  useEffect(() => {
    // Every change takes a new number; an answer for an older number is ignored.
    const mine = ++latest.current;
    if (!brief.trim()) {
      setParsed(null);
      setParseError("");
      setReading(false);
      return;
    }
    const timer = window.setTimeout(async () => {
      setReading(true);
      const res = await parseBriefAction(brief).catch(() => ({ ok: false as const, error: "no answer" }));
      if (mine !== latest.current) return;
      setReading(false);
      setParsed(res.ok ? res.parsed : null);
      setParseError(res.ok ? "" : res.error);
    }, DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [brief]);

  const [info, setInfo] = useState<{ site: string; data: Awaited<ReturnType<typeof siteStateAction>> }>({
    site: "",
    data: null,
  });
  useEffect(() => {
    if (!site) return;
    let stale = false;
    siteStateAction(site)
      .then((data) => !stale && setInfo({ site, data }))
      .catch(() => !stale && setInfo({ site, data: null }));
    return () => {
      stale = true;
    };
  }, [site]);
  const setup = info.site === site ? info.data : null;
  const noAi = setup?.aiReady === false;
  const chosen = sites.find((s) => s.slug === site);
  // Autopilot needs the site's own answer before we can say who approves; wait for it.
  const promise =
    chosen && (chosen.automation !== "autopilot" || info.site === site)
      ? approvalPromise(chosen.automation, setup?.personApproves ?? null, chosen.live)
      : "";

  return (
    <form action={formAction} className="max-w-3xl space-y-5">
      {state.error ? (
        <div role="alert">
          <Alert tone="error">{state.error}</Alert>
        </div>
      ) : null}

      <div className="space-y-1">
        <label htmlFor="new-site" className={LABEL}>
          Site
        </label>
        {/* keyed by attempt: React resets forms after an action, and a select does not restore itself */}
        <select
          key={state.attempt}
          id="new-site"
          name="site"
          required
          // defaultValue (not value) so that reset restores the chosen site
          defaultValue={site}
          onChange={(e) => setSite(e.target.value)}
          className={FIELD}
        >
          <option value="">Choose a site</option>
          {sites.map((s) => (
            <option key={s.slug} value={s.slug}>
              {s.name}
            </option>
          ))}
        </select>
      </div>

      {noAi ? (
        <Alert tone="warn">
          This site has no AI key yet, so nothing can be written.{" "}
          <Link href={`/sites/${encodeURIComponent(site)}/settings?tab=ai`} className="font-medium underline">
            Add the AI key
          </Link>
          . You can still save the article for later.
        </Alert>
      ) : null}

      <div className="space-y-1">
        <label htmlFor="new-brief" className={LABEL}>
          Paste your brief
        </label>
        <p id="new-brief-help" className={HELP}>
          Plain writing is fine. Labels help: Topic, Main keyword, Reader, Goal, Slug, Cover, Include, Internal links,
          Rules.
        </p>
        <details className={HELP}>
          <summary className="touch-h cursor-pointer text-accent">See an example</summary>
          <pre className="mt-1 whitespace-pre-wrap rounded-md border border-line bg-surface/60 p-3 font-mono text-[11px] leading-5">
            {EXAMPLE}
          </pre>
        </details>
        <textarea
          id="new-brief"
          name="brief"
          rows={12}
          maxLength={BRIEF_MAX}
          value={brief}
          onChange={(e) => setBrief(e.target.value)}
          aria-describedby="new-brief-help new-brief-count"
          className={FIELD}
        />
        <p id="new-brief-count" className={HELP}>
          {brief.length} of {BRIEF_MAX} characters
          {brief.length >= BRIEF_MAX ? ". The limit is reached, so check that the end was not cut off." : ""}
        </p>
      </div>

      <SectionCard title="What we understood">
        <div aria-live="polite">
          {reading ? <p className={HELP}>Reading your brief…</p> : null}
          {parseError ? <p className={HELP}>Could not read the brief just now: {parseError}</p> : null}
          {parsed ? (
            <Understood parsed={parsed} keyword={keyword.trim()} title={title.trim()} />
          ) : !reading && !parseError ? (
            <p className={HELP}>Paste a brief and the main points appear here. Nothing is saved yet.</p>
          ) : null}
        </div>
      </SectionCard>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1">
          <label htmlFor="new-keyword" className={LABEL}>
            Keyword (optional)
          </label>
          <input
            id="new-keyword"
            name="keyword"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            onKeyDown={noEnterSubmit}
            aria-describedby="new-keyword-help"
            className={FIELD}
          />
          <p id="new-keyword-help" className={HELP}>
            Only needed if your brief does not say.
          </p>
        </div>
        <div className="space-y-1">
          <label htmlFor="new-title" className={LABEL}>
            Title (optional)
          </label>
          <input
            id="new-title"
            name="title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={noEnterSubmit}
            aria-describedby="new-title-help"
            className={FIELD}
          />
          <p id="new-title-help" className={HELP}>
            Only needed if your brief does not say.
          </p>
        </div>
      </div>

      <div className="space-y-1">
        <label htmlFor="new-evidence" className={LABEL}>
          Real details from your business (optional)
        </label>
        <p id="new-evidence-help" className={HELP}>
          A post needs at least one true detail to pass the final check: a number, a customer situation, or how you do
          the work. We do not make these up.
        </p>
        <textarea
          id="new-evidence"
          name="owner_evidence"
          rows={4}
          maxLength={4000}
          value={evidence}
          onChange={(e) => setEvidence(e.target.value)}
          aria-describedby="new-evidence-help"
          className={FIELD}
        />
      </div>

      <p aria-live="polite" className="text-sm leading-6 text-ink-dim">
        {promise ? (
          <>
            {promise}{" "}
            <Link href={`/sites/${encodeURIComponent(site)}/settings?tab=cadence`} className="font-medium text-accent underline">
              Change this
            </Link>
          </>
        ) : null}
      </p>

      {/* The click is noted here so only the pressed button says what it is doing. */}
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="contents" onClickCapture={() => setClicked("write")}>
          <PendingButton
            name="instant"
            value="1"
            className={`${BTN_PRIMARY} touch-h px-5`}
            pendingLabel={clicked === "write" ? "Starting…" : "Write it now"}
          >
            Write it now
          </PendingButton>
        </div>
        <div className="contents" onClickCapture={() => setClicked("save")}>
          <PendingButton
            name="instant"
            value="0"
            className={`${BTN_GHOST} touch-h px-5`}
            pendingLabel={clicked === "save" ? "Saving…" : "Save for later"}
          >
            Save for later
          </PendingButton>
        </div>
      </div>
    </form>
  );
}

function Understood({ parsed, keyword, title }: { parsed: ParsedBrief; keyword: string; title: string }) {
  const rows: [string, string][] = [
    ["Keyword", keyword || parsed.keyword || ""],
    ["Title", title || parsed.title || ""],
    ["Page address (slug)", parsed.slug || ""],
    ["Reader", parsed.reader || ""],
    ["Goal", parsed.goal || ""],
    ["Links to include", (parsed.internal_links || []).join(", ")],
    ["Number of FAQs", parsed.faq_count ? String(parsed.faq_count) : ""],
  ];
  return (
    <dl className="space-y-2 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="grid gap-0.5 sm:grid-cols-[160px_1fr]">
          <dt className="text-ink-faint">{label}</dt>
          <dd className={`min-w-0 break-words ${value ? "text-ink" : "text-ink-faint"}`}>{value || "Not in the brief"}</dd>
        </div>
      ))}
    </dl>
  );
}
