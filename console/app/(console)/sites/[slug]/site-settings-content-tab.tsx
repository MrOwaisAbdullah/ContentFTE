"use client";

// Brand voice and content tab of the site settings screen (CON-12).
import { BusinessFields } from "./site-settings-business-fields";

export interface ContentTabProps {
  minWords: number;
  setMinWords: (v: number) => void;
  generateFaqs: boolean;
  setGenerateFaqs: (v: boolean) => void;
  brandVoice: string;
  setBrandVoice: (v: string) => void;
  allowedDomains: string;
  setAllowedDomains: (v: string) => void;
  settings: Record<string, unknown>;
}

export function ContentTab({
  minWords,
  setMinWords,
  generateFaqs,
  setGenerateFaqs,
  brandVoice,
  setBrandVoice,
  allowedDomains,
  setAllowedDomains,
  settings,
}: ContentTabProps) {
  return (
    <div className="space-y-6 animate-fadeIn">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
          <label htmlFor="site-cadence-settings-min-words" className="block text-xs font-semibold text-ink">
            Shortest article length
          </label>
          <div className="flex items-center gap-2 mt-1">
            <input
              id="site-cadence-settings-min-words"
              type="number"
              name="min_words"
              min="800"
              max="4000"
              step="100"
              value={minWords}
              onChange={(e) => setMinWords(parseInt(e.target.value, 10) || 1500)}
              className="w-28 px-3 py-1.5 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
            />
            <span className="text-xs text-ink-faint">words</span>
          </div>
          <p className="text-[11px] text-ink-faint mt-1">
            New articles are written to at least this many words.
          </p>
        </div>

        <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20 flex flex-col justify-between">
          <div>
            <span className="block text-xs font-semibold text-ink">Questions and answers</span>
            <p className="text-[11px] text-ink-faint mt-1">
              Adds a short questions section at the end and marks it up so search engines can read it.
            </p>
          </div>
          <label className="flex items-center gap-2 mt-2 cursor-pointer">
            <input
              type="checkbox"
              name="generate_faqs"
              value="1"
              checked={generateFaqs}
              onChange={(e) => setGenerateFaqs(e.target.checked)}
              className="h-4 w-4 accent-accent rounded"
            />
            <span className="text-xs font-medium text-ink">Add a questions section</span>
          </label>
        </div>
      </div>

      <div className="space-y-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="site-cadence-settings-brand-voice-prompt"
            className="block text-xs font-semibold uppercase tracking-wider text-ink"
          >
            How your posts should sound
          </label>
        </div>
        <textarea
          id="site-cadence-settings-brand-voice-prompt"
          name="brand_voice_prompt"
          rows={8}
          value={brandVoice}
          onChange={(e) => setBrandVoice(e.target.value)}
          placeholder="Who reads you, what tone you want, and words to avoid."
          className="w-full px-3 py-2 rounded-lg border border-line bg-card text-xs text-ink focus:outline-none focus:border-accent font-sans leading-relaxed"
        />
        <p className="text-[11px] text-ink-faint">
          Used for every new article on this site.
        </p>
      </div>

      <div className="space-y-1.5">
        <label
          htmlFor="site-settings-allowed-domains"
          className="block text-xs font-semibold uppercase tracking-wider text-ink"
        >
          Websites your posts may link to
        </label>
        <textarea
          id="site-settings-allowed-domains"
          name="allowed_domains"
          rows={3}
          value={allowedDomains}
          onChange={(e) => setAllowedDomains(e.target.value)}
          placeholder="One per line, for example shop.example.com"
          className="w-full px-3 py-2 rounded-lg border border-line bg-card text-xs text-ink focus:outline-none focus:border-accent font-mono leading-relaxed"
        />
        <p className="text-[11px] text-ink-faint">
          Your own website and a post&apos;s cited sources are always allowed. Add your other domains here.
        </p>
      </div>

      <BusinessFields settings={settings} />
    </div>
  );
}
