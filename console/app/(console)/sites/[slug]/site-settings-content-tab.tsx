"use client";

// Brand voice and content tab of the site settings screen (CON-12).
export interface ContentTabProps {
  minWords: number;
  setMinWords: (v: number) => void;
  generateFaqs: boolean;
  setGenerateFaqs: (v: boolean) => void;
  brandVoice: string;
  setBrandVoice: (v: string) => void;
  monthlyBudget: string;
  setMonthlyBudget: (v: string) => void;
}

export function ContentTab({
  minWords,
  setMinWords,
  generateFaqs,
  setGenerateFaqs,
  brandVoice,
  setBrandVoice,
  monthlyBudget,
  setMonthlyBudget,
}: ContentTabProps) {
  return (
    <div className="space-y-6 animate-fadeIn">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
          <label htmlFor="site-cadence-settings-min-words" className="block text-xs font-semibold text-ink">
            Target Minimum Word Count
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
            Enforces article depth. Generator will plan sufficient H2/H3 sub-sections to satisfy this target.
          </p>
        </div>

        <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20 flex flex-col justify-between">
          <div>
            <span className="block text-xs font-semibold text-ink">FAQ Generation &amp; Schema</span>
            <p className="text-[11px] text-ink-faint mt-1">
              Automatically appends a comprehensive FAQ section and generates Article + FAQPage JSON-LD schemas.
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
            <span className="text-xs font-medium text-ink">Generate FAQs &amp; JSON-LD Schema</span>
          </label>
        </div>
      </div>

      <div className="space-y-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="site-cadence-settings-brand-voice-prompt"
            className="block text-xs font-semibold uppercase tracking-wider text-ink"
          >
            Brand Voice &amp; Tone Instructions
          </label>
          <span className="text-[11px] text-ink-faint">Passed to Writer System Prompt</span>
        </div>
        <textarea
          id="site-cadence-settings-brand-voice-prompt"
          name="brand_voice_prompt"
          rows={4}
          value={brandVoice}
          onChange={(e) => setBrandVoice(e.target.value)}
          placeholder="e.g. Tone should be authoritative, technical, yet approachable. Avoid buzzwords like 'revolutionary'. Use clear code examples and real-world analogies."
          className="w-full px-3 py-2 rounded-lg border border-line bg-card text-xs text-ink focus:outline-none focus:border-accent font-sans leading-relaxed"
        />
        <p className="text-[11px] text-ink-faint">
          Custom instructions injected into the Content Agent prompt for every article created under this site.
        </p>
      </div>

      <div className="space-y-1.5">
        <label htmlFor="budget_monthly_usd" className="block text-xs font-semibold uppercase tracking-wider text-ink">
          Monthly spend cap (USD)
        </label>
        <input
          id="budget_monthly_usd"
          type="number"
          name="budget_monthly_usd"
          min={0}
          step="0.01"
          inputMode="decimal"
          value={monthlyBudget}
          onChange={(e) => setMonthlyBudget(e.target.value)}
          placeholder="0 = no cap"
          className="w-40 px-3 py-2 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
        />
        <p className="text-[11px] text-ink-faint">
          Once this site&apos;s month-to-date spend reaches the cap, the engine refuses writing and image generation
          for it (publishing and reading keep working) until next month or until you raise the cap. Protects you
          from one client running up the bill.
        </p>
      </div>
    </div>
  );
}
