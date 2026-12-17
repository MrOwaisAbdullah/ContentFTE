"use client";

// Posting cadence tab of the site settings screen (CON-12).
import { Badge } from "@/components/ui/badge";
import { CADENCE_OPTIONS } from "./site-settings-shared";

export interface CadenceTabProps {
  frequency: string;
  setFrequency: (v: string) => void;
  maxPosts: number;
  setMaxPosts: (v: number) => void;
  publishMode: string;
  setPublishMode: (v: string) => void;
  requireApproval: boolean;
  setRequireApproval: (v: boolean) => void;
  autoPublish: boolean;
  setAutoPublish: (v: boolean) => void;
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
  requireApproval,
  setRequireApproval,
  autoPublish,
  setAutoPublish,
  enforceCadence,
  setEnforceCadence,
}: CadenceTabProps) {
  return (
    <div className="space-y-6 animate-fadeIn">
      <div className="space-y-2">
        <span className="block text-xs font-semibold uppercase tracking-wider text-ink" id="cadence-frequency-label">
          Posting Frequency / Cadence
        </span>
        <div role="radiogroup" aria-labelledby="cadence-frequency-label" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {CADENCE_OPTIONS.map((opt) => {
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
            Max Posts Per Cadence Window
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
            <span className="text-xs text-ink-faint">post(s) per interval</span>
          </div>
          <p className="text-[11px] text-ink-faint mt-1">
            Guarantees no more than {maxPosts} article(s) are published within a single{" "}
            {frequency.replace(/_/g, " ")} window.
          </p>
        </div>

        <div className="space-y-1.5 rounded-xl border border-line p-3.5 bg-surface/20">
          <span className="block text-xs font-semibold text-ink" id="cadence-publish-mode-label">
            Target Publish Mode on CMS
          </span>
          <div role="radiogroup" aria-labelledby="cadence-publish-mode-label" className="grid grid-cols-2 gap-2 mt-1">
            <label
              className={`flex items-center justify-center gap-1.5 py-1.5 px-3 rounded-lg border text-xs font-medium cursor-pointer transition-all ${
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
                className="hidden"
              />
              <span>Draft (Safe)</span>
            </label>
            <label
              className={`flex items-center justify-center gap-1.5 py-1.5 px-3 rounded-lg border text-xs font-medium cursor-pointer transition-all ${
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
                className="hidden"
              />
              <span>Live Public</span>
            </label>
          </div>
          <p className="text-[11px] text-ink-faint mt-1">
            {publishMode === "draft"
              ? "Creates articles as Drafts in WordPress/CMS for operator signoff before public view."
              : "Pushes articles directly to public status on the live site."}
          </p>
        </div>
      </div>

      <div className="space-y-3 pt-2 border-t border-line/60">
        <span className="block text-xs font-semibold uppercase tracking-wider text-ink">
          Approval &amp; Automation Guardrails
        </span>

        <div className="flex items-start gap-3 p-3.5 rounded-xl border border-line bg-surface/20">
          <input
            type="checkbox"
            id="require_approval"
            name="require_approval"
            value="1"
            checked={requireApproval}
            onChange={(e) => setRequireApproval(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-accent rounded"
          />
          <div className="space-y-0.5 flex-1">
            <label htmlFor="require_approval" className="text-xs font-semibold text-ink cursor-pointer flex items-center gap-1.5">
              <span>Require Explicit Operator Approval</span>
              <Badge variant="outline" className="text-[10px] border-emerald-500/40 text-emerald-500 py-0 px-1.5">
                Recommended
              </Badge>
            </label>
            <p className="text-[11px] text-ink-faint">
              Prevents automated publishing. All pipeline-generated articles stay in <code>Pending Review</code>{" "}
              until you review and click <b>Approve</b>.
            </p>
          </div>
        </div>

        <div className="flex items-start gap-3 p-3.5 rounded-xl border border-line bg-surface/20">
          <input
            type="checkbox"
            id="auto_publish"
            name="auto_publish"
            value="1"
            checked={autoPublish}
            onChange={(e) => setAutoPublish(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-accent rounded"
          />
          <div className="space-y-0.5 flex-1">
            <label htmlFor="auto_publish" className="text-xs font-semibold text-ink cursor-pointer flex items-center gap-1.5">
              <span>Autonomous Dispatch on Cadence Window</span>
              <Badge variant="outline" className="text-[10px] border-accent/40 text-accent py-0 px-1.5">
                Automation
              </Badge>
            </label>
            <p className="text-[11px] text-ink-faint">
              When active, once an article is approved, the background scheduler automatically publishes it when
              the <code>{frequency}</code> slot arrives.
            </p>
          </div>
        </div>

        <div className="flex items-start gap-3 p-3.5 rounded-xl border border-line bg-surface/20">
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
              Enforce the post cap on every publish
            </label>
            <p className="text-[11px] text-ink-faint">
              Refuse to publish once <code>{maxPosts}</code> post{maxPosts === 1 ? "" : "s"} already went out in the
              current <code>{frequency}</code> window (a one-off <em>force</em> still overrides). Off = the cadence
              is only a guide for the scheduler.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
