"use client";

// Posting cadence tab of the site settings screen (CON-12).
import { Badge } from "@/components/ui/badge";
import { AUTOMATION_OPTIONS, type AutomationLevel } from "@/lib/automation";
import { CADENCE_OPTIONS } from "./site-settings-shared";

export interface CadenceTabProps {
  frequency: string;
  setFrequency: (v: string) => void;
  maxPosts: number;
  setMaxPosts: (v: number) => void;
  publishMode: string;
  setPublishMode: (v: string) => void;
  automation: AutomationLevel;
  setAutomation: (v: AutomationLevel) => void;
  personApproves: boolean;
  setPersonApproves: (v: boolean) => void;
  /** The site's content rules are not set to block, so Autopilot approves by itself whatever is chosen. */
  rulesOff: boolean;
  enforceCadence: boolean;
  setEnforceCadence: (v: boolean) => void;
}

export function CadenceTab({
  frequency,
  setFrequency,
  maxPosts,
  setMaxPosts,
  publishMode,
  setPublishMode,
  automation,
  setAutomation,
  personApproves,
  setPersonApproves,
  rulesOff,
  enforceCadence,
  setEnforceCadence,
}: CadenceTabProps) {
  const scheduleMatters = automation !== "off";
  return (
    <div className="space-y-6 animate-fadeIn">
      <div className="space-y-2">
        <span className="block text-xs font-semibold uppercase tracking-wider text-ink" id="cadence-automation-label">
          What should run automatically?
        </span>
        <div role="radiogroup" aria-labelledby="cadence-automation-label" className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
          {AUTOMATION_OPTIONS.map((opt) => {
            const isSelected = automation === opt.value;
            return (
              <label
                key={opt.value}
                className={`flex flex-col p-3 rounded-xl border cursor-pointer transition-all ${
                  isSelected
                    ? "border-accent bg-accent/10 shadow-xs ring-1 ring-accent"
                    : "border-line bg-card hover:border-line-dim hover:bg-surface/30"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className={`text-xs font-bold ${isSelected ? "text-accent" : "text-ink"}`}>
                    {opt.label}
                    {opt.value === "review" && (
                      <Badge variant="outline" className="ml-1.5 text-[10px] border-emerald-500/40 text-emerald-500 py-0 px-1.5">
                        Recommended
                      </Badge>
                    )}
                  </span>
                  <input
                    type="radio"
                    name="automation"
                    value={opt.value}
                    checked={isSelected}
                    onChange={() => setAutomation(opt.value)}
                    className="h-3.5 w-3.5 accent-accent"
                  />
                </div>
                <span className="mt-1 text-[11px] text-ink-faint leading-snug">{opt.sub}</span>
              </label>
            );
          })}
        </div>
      </div>

      {automation === "autopilot" && (
        <fieldset className="space-y-2 rounded-xl border border-line bg-surface/20 p-3.5">
          <legend className="px-1 text-xs font-semibold uppercase tracking-wider text-ink">Who approves posts?</legend>
          {[
            { value: true, label: "I approve each post before it is published", note: "Recommended. Nothing goes out unseen." },
            {
              value: false,
              label: "Approve automatically when a post passes every check",
              note: "Risk: the checks cannot tell whether a post is correct, so a mistake can be published before you see it.",
            },
          ].map((o) => (
            <label key={String(o.value)} className="touch-h flex cursor-pointer items-start gap-2.5">
              <input
                type="radio"
                name="person_approves"
                value={o.value ? "1" : "0"}
                checked={personApproves === o.value}
                onChange={() => setPersonApproves(o.value)}
                className="mt-0.5 h-4 w-4 shrink-0 accent-accent"
              />
              <span>
                <span className="block text-xs font-semibold text-ink">{o.label}</span>
                <span className="block text-[11px] text-ink-faint">{o.note}</span>
              </span>
            </label>
          ))}
          {rulesOff && personApproves && (
            <p className="text-[11px] font-semibold text-amber-700 dark:text-amber-300">
              Note: content rules are not set to block for this site, so Autopilot currently approves posts itself.
            </p>
          )}
        </fieldset>
      )}

      <div className="space-y-2" hidden={!scheduleMatters}>
        <span className="block text-xs font-semibold uppercase tracking-wider text-ink" id="cadence-frequency-label">
          Posting schedule
        </span>
        <div role="radiogroup" aria-labelledby="cadence-frequency-label" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {CADENCE_OPTIONS.filter((opt) => opt.value !== "manual").map((opt) => {
            const isSelected = frequency === opt.value;
            return (
              <label
                key={opt.value}
                className={`flex flex-col p-3 rounded-xl border cursor-pointer transition-all ${
                  isSelected
                    ? "border-accent bg-accent/10 shadow-xs ring-1 ring-accent"
                    : "border-line bg-card hover:border-line-dim hover:bg-surface/30"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className={`text-xs font-bold ${isSelected ? "text-accent" : "text-ink"}`}>{opt.label}</span>
                  <input
                    type="radio"
                    name="posting_frequency"
                    value={opt.value}
                    checked={isSelected}
                    onChange={() => setFrequency(opt.value)}
                    className="h-3.5 w-3.5 accent-accent"
                  />
                </div>
                <span className="mt-1 text-[11px] text-ink-faint leading-snug">{opt.sub}</span>
              </label>
            );
          })}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
        <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
          <label htmlFor="site-cadence-settings-max-posts-per-cadence" className="block text-xs font-semibold text-ink">
            Most posts each time
          </label>
          <div className="flex items-center gap-2 mt-1">
            <input
              id="site-cadence-settings-max-posts-per-cadence"
              type="number"
              name="max_posts_per_cadence"
              min="1"
              max="10"
              value={maxPosts}
              onChange={(e) => setMaxPosts(parseInt(e.target.value, 10) || 1)}
              className="w-20 px-3 py-1.5 rounded-lg border border-line bg-card font-mono text-xs text-ink focus:outline-none focus:border-accent"
            />
            <span className="text-xs text-ink-faint">post(s)</span>
          </div>
          <p className="text-[11px] text-ink-faint mt-1">
            At most {maxPosts} article{maxPosts === 1 ? "" : "s"} each {frequency.replace(/_/g, " ")} period.
          </p>
        </div>

        <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
          <span className="block text-xs font-semibold text-ink" id="cadence-publish-mode-label">
            When an article is published
          </span>
          <div role="radiogroup" aria-labelledby="cadence-publish-mode-label" className="grid grid-cols-2 gap-2 mt-1">
            <label
              className={`flex items-center justify-center gap-1.5 py-1.5 px-3 rounded-lg border text-xs font-medium cursor-pointer transition-all focus-within:ring-2 focus-within:ring-accent ${
                publishMode === "draft"
                  ? "border-accent bg-accent/15 text-accent font-semibold"
                  : "border-line bg-card text-ink-dim hover:text-ink"
              }`}
            >
              <input
                type="radio"
                name="publish_mode"
                value="draft"
                checked={publishMode === "draft"}
                onChange={() => setPublishMode("draft")}
                className="sr-only"
              />
              <span>Save as WordPress draft</span>
            </label>
            <label
              className={`flex items-center justify-center gap-1.5 py-1.5 px-3 rounded-lg border text-xs font-medium cursor-pointer transition-all focus-within:ring-2 focus-within:ring-accent ${
                publishMode === "publish"
                  ? "border-accent bg-accent/15 text-accent font-semibold"
                  : "border-line bg-card text-ink-dim hover:text-ink"
              }`}
            >
              <input
                type="radio"
                name="publish_mode"
                value="publish"
                checked={publishMode === "publish"}
                onChange={() => setPublishMode("publish")}
                className="sr-only"
              />
              <span>Publish live</span>
            </label>
          </div>
          <p className="text-[11px] text-ink-faint mt-1">
            {publishMode === "draft"
              ? "The post is created as a draft on your site, so you can give it a last look in WordPress."
              : "The post goes public on your site straight away."}
          </p>
        </div>
      </div>

      <details className="group rounded-xl border border-line bg-surface/20 px-3.5 py-2.5">
        <summary className="cursor-pointer select-none text-xs font-semibold text-ink-dim group-open:text-ink">
          Advanced
        </summary>
        <div className="flex items-start gap-3 pt-3">
          <input
            type="checkbox"
            id="enforce_cadence"
            name="enforce_cadence"
            value="1"
            checked={enforceCadence}
            onChange={(e) => setEnforceCadence(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-accent rounded"
          />
          <div className="space-y-0.5 flex-1">
            <label htmlFor="enforce_cadence" className="text-xs font-semibold text-ink cursor-pointer">
              Apply the post limit to manual publishing too
            </label>
            <p className="text-[11px] text-ink-faint">
              Automatic publishing always respects the limit. With this on, a publish you start yourself is also
              refused once {maxPosts} post{maxPosts === 1 ? "" : "s"} went out in the current period. You can still force a single publish.
            </p>
          </div>
        </div>
      </details>
    </div>
  );
}
