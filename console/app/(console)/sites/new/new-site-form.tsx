"use client";

import { useActionState, useState } from "react";
import { ArrowRight } from "lucide-react";
import { createSiteAction, type NewSiteState } from "@/actions/instances";
import { PendingButton } from "@/lib/interactive";
import { siteIdFrom } from "@/lib/site-id";
import { Alert, BTN_PRIMARY } from "@/lib/ui";

const field =
  "touch-h w-full rounded-lg border border-line bg-card px-3 py-2.5 text-sm text-ink focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent";
const label = "block text-sm font-semibold text-ink";

const PLATFORMS = [
  { value: "wordpress", title: "WordPress", hint: "Posts are sent straight to your site." },
  { value: "custom", title: "Another website", hint: "Finished posts are sent to an address on your site. A developer adds a small piece of code once." },
];

export function NewSiteForm({ engines }: { engines: { slug: string; name: string }[] }) {
  const [state, action] = useActionState<NewSiteState, FormData>(createSiteAction, {});
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [platform, setPlatform] = useState("wordpress");
  const [elsewhere, setElsewhere] = useState(false);
  const [visitorUrl, setVisitorUrl] = useState("");
  const split = platform === "wordpress" && elsewhere;
  const [typedId, setTypedId] = useState<string | null>(null);
  const [engine, setEngine] = useState(engines.length === 1 ? engines[0].slug : "");
  const id = typedId ?? siteIdFrom(name, url);

  return (
    <form action={action} className="space-y-6 rounded-xl border border-line bg-card p-5 sm:p-6">
      {state.err ? <Alert tone="error">{state.err}</Alert> : null}

      <fieldset>
        <legend className={`${label} mb-2`}>What is your site built with?</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {PLATFORMS.map((p) => (
            <label
              key={p.value}
              className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 focus-within:ring-2 focus-within:ring-accent ${
                platform === p.value ? "border-accent bg-accent/10" : "border-line hover:border-ink-faint"
              }`}
            >
              <input
                type="radio"
                name="site_type"
                value={p.value}
                checked={platform === p.value}
                onChange={() => setPlatform(p.value)}
                className="mt-0.5 h-4 w-4 shrink-0 accent-accent"
              />
              <span>
                <span className="block text-sm font-semibold text-ink">{p.title}</span>
                <span className="block text-xs text-ink-faint">{p.hint}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <div className="space-y-1.5">
        <label htmlFor="new-site-name" className={label}>Site name</label>
        <input id="new-site-name" name="name" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} className={field} />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="new-site-url" className={label}>{split ? "WordPress address" : "Site address"}</label>
        <input
          id="new-site-url"
          name="base_url"
          required
          inputMode="url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          className={field}
          aria-describedby="new-site-url-help"
        />
        <p id="new-site-url-help" className="text-xs text-ink-faint">
          {split ? "Where you sign in to WordPress, for example cms.mysite.com." : "For example mysite.com. We add https:// for you."}
        </p>
      </div>

      {platform === "wordpress" ? (
        <div className="space-y-3">
          <label className="touch-h flex cursor-pointer items-start gap-2.5 text-sm text-ink">
            <input
              type="checkbox"
              name="split_address"
              value="1"
              checked={elsewhere}
              onChange={(e) => setElsewhere(e.target.checked)}
              className="mt-0.5 h-4 w-4 shrink-0 accent-accent"
            />
            <span>
              People read my site at another address
              <span className="block text-xs text-ink-faint">
                Only if WordPress just holds the content and another website shows it (a headless site).
              </span>
            </span>
          </label>
          {elsewhere ? (
            <div className="space-y-1.5">
              <label htmlFor="new-site-visitor-url" className={label}>Address your visitors use</label>
              <input
                id="new-site-visitor-url"
                name="visitor_url"
                required
                inputMode="url"
                value={visitorUrl}
                onChange={(e) => setVisitorUrl(e.target.value)}
                className={field}
                aria-describedby="new-site-visitor-help"
              />
              <p id="new-site-visitor-help" className="text-xs text-ink-faint">Links to your posts, and search engines, use this one.</p>
            </div>
          ) : null}
        </div>
      ) : null}

      <details className="rounded-lg border border-line px-3 py-2">
        <summary className="touch-h flex cursor-pointer items-center text-sm text-ink-dim">
          More options
          {id ? <span className="ml-2 font-mono text-xs text-ink-faint">ID: {id}</span> : null}
        </summary>
        <div className="space-y-4 pb-2 pt-3">
          <div className="space-y-1.5">
            <label htmlFor="new-site-id" className={label}>Short ID</label>
            <input
              id="new-site-id"
              value={id}
              maxLength={63}
              spellCheck={false}
              onChange={(e) => setTypedId(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-"))}
              className={`${field} font-mono`}
            />
            <p className="text-xs text-ink-faint">Used in addresses here. Made from the name; it cannot be changed later.</p>
          </div>
          {engines.length ? (
            <div className="space-y-1.5">
              <label htmlFor="new-site-engine" className={label}>Engine</label>
              <select id="new-site-engine" value={engine} onChange={(e) => setEngine(e.target.value)} className={field}>
                <option value="">None (use the shared defaults)</option>
                {engines.map((e) => (
                  <option key={e.slug} value={e.slug}>{e.name}</option>
                ))}
              </select>
            </div>
          ) : null}
        </div>
      </details>
      {/* Outside the closed section, so they are always sent. */}
      <input type="hidden" name="slug" value={id} />
      <input type="hidden" name="engine_slug" value={engine} />

      <div className="flex flex-col gap-3 border-t border-line/60 pt-5 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs text-ink-faint">Nothing is published until you say so.</p>
        <PendingButton className={`touch-h ${BTN_PRIMARY} justify-center px-5 py-2.5 text-sm`} pendingLabel="Adding the site…">
          Add site and continue
          <ArrowRight className="h-4 w-4" aria-hidden />
        </PendingButton>
      </div>
    </form>
  );
}
