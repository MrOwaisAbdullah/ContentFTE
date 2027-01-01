// What the business sells and who writes for it, on the site settings' content tab.
const FIELD =
  "w-full px-3 py-2 rounded-lg border border-line bg-card text-xs text-ink focus:outline-none focus:border-accent";
const HEADING = "block text-xs font-semibold uppercase tracking-wider text-ink";

type Json = Record<string, unknown>;
const obj = (v: unknown): Json => (v && typeof v === "object" ? (v as Json) : {});
const text = (v: unknown): string => (typeof v === "string" ? v : "");

const COUNTRIES = [
  [2586, "Pakistan"], [2356, "India"], [2784, "United Arab Emirates"], [2682, "Saudi Arabia"], [2840, "United States"],
  [2826, "United Kingdom"], [2124, "Canada"], [2036, "Australia"], [2372, "Ireland"], [2276, "Germany"], [2250, "France"],
  [2702, "Singapore"], [2554, "New Zealand"], [2710, "South Africa"], [2566, "Nigeria"], [2404, "Kenya"],
] as const;

export function BusinessFields({ settings }: { settings: Json }) {
  const offers = (Array.isArray(settings.offers) ? settings.offers : [])
    .map(obj)
    .map((o) => (text(o.name) ? `${text(o.name)} | ${text(o.url)}` : text(o.url)))
    .join("\n");
  const seo = obj(settings.seo);
  const identity = obj(settings.identity);
  const author = obj(identity.author);
  const publisher = obj(identity.publisher);
  const people = [
    ["author_name", "Author's name", text(author.name)],
    ["author_job_title", "Author's job title", text(author.job_title)],
    ["author_url", "Page about the author (address)", text(author.url)],
    ["publisher_name", "Business name", text(publisher.name)],
    ["publisher_logo_url", "Logo picture (address)", text(publisher.logo_url)],
  ] as const;

  return (
    <>
      <input type="hidden" name="business_fields" value="1" />
      <div className="space-y-1.5">
        <label htmlFor="site-settings-offers" className={HEADING}>
          What you sell
        </label>
        <textarea
          id="site-settings-offers"
          name="offers"
          rows={5}
          defaultValue={offers}
          placeholder="Chatbot setup | https://example.com/services/chatbots/"
          className={`${FIELD} font-mono leading-relaxed`}
        />
        <p className="text-[11px] text-ink-faint">
          One service or product per line, as name | full address. The writer links to these addresses only.
        </p>
        <label className="flex items-center gap-2 pt-1 cursor-pointer">
          <input
            type="checkbox"
            name="client_site"
            value="1"
            defaultChecked={obj(settings.content_rules).client_site === true}
            className="h-4 w-4 accent-accent rounded"
          />
          <span className="text-xs font-medium text-ink">This is a client site: every post must link to one of these</span>
        </label>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label className="space-y-1 text-xs text-ink-dim">
          <span>Main country your readers are in</span>
          <select name="location_code" defaultValue={String(seo.location_code ?? "")} className={FIELD}>
            <option value="">Not set</option>
            {COUNTRIES.map(([code, label]) => (
              <option key={code} value={code}>{label}</option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-xs text-ink-dim">
          <span>Language code</span>
          <input type="text" name="language_code" defaultValue={text(seo.language_code)} placeholder="en" maxLength={10} className={FIELD} />
        </label>
      </div>

      <fieldset className="space-y-2">
        <legend className={HEADING}>Who writes these posts</legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {people.map(([name, label, value]) => (
            <label key={name} className="space-y-1 text-xs text-ink-dim">
              <span>{label}</span>
              <input type="text" name={name} defaultValue={value} maxLength={300} className={FIELD} />
            </label>
          ))}
        </div>
        <p className="text-[11px] text-ink-faint">Search engines are told this. Leave the author empty rather than invent one.</p>
      </fieldset>
    </>
  );
}
