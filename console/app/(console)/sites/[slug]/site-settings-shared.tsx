"use client";

// Shared pieces of the site settings tabs, split out of site-cadence-settings.tsx (CON-12):
// option lists, the secret clear checkbox, the section tab nav and the cadence telemetry card.
import { automationLabel, type AutomationLevel } from "@/lib/automation";
import { CheckCircle2, Clock, FileText, Gauge, ImageIcon, KeyRound, Lock, Zap } from "lucide-react";
import type { SiteCadenceStatus } from "@/lib/engine";
import { Badge } from "@/components/ui/badge";
import { fmtDateTimeUtc } from "@/lib/format";

export type TabKey = "cadence" | "wordpress" | "ai" | "images" | "content" | "seo";
export type SecretsSet = Record<string, boolean>;

export const CADENCE_OPTIONS = [
  { value: "daily", label: "Daily", sub: "1 post every 24 hours" },
  { value: "every_2_days", label: "Every 2 Days", sub: "1 post every 48 hours (Recommended)" },
  { value: "twice_a_week", label: "Twice a Week", sub: "Every 3 to 4 days (~8/month)" },
  { value: "weekly", label: "Weekly", sub: "1 post every 7 days (~4/month)" },
  { value: "biweekly", label: "Bi-Weekly", sub: "1 post every 14 days (~2/month)" },
  { value: "monthly", label: "Monthly", sub: "1 post every 30 days (~1/month)" },
  { value: "manual", label: "Manual Only", sub: "Never auto-publish; manual trigger only" },
];

export const VLM_OPTIONS = [
  { value: "qwen/qwen3-vl-30b-a3b-instruct", label: "Qwen 3 VL 30B Instruct (Recommended - High Precision)" },
  { value: "qwen/qwen3-vl-8b-instruct", label: "Qwen 3 VL 8B Instruct (Fast & Economic)" },
  { value: "deepseek/deepseek-vl", label: "DeepSeek Vision 7B" },
];

export const IMAGE_PREF_OPTIONS = [
  { value: "stock_first", label: "Stock Photos First (Recommended)", sub: "Uses curated stock photos for real illustrations; fallback to AI diagrams" },
  { value: "ai_first", label: "AI Generated First", sub: "Generate illustrations via AI models; fallback to stock if quota or safety triggers" },
  { value: "stock_only", label: "Stock Photos Only", sub: "Never use AI image generation; stock photos and diagrams only" },
];

/** Opt-in removal of a stored secret. Blank inputs keep the value, so deleting needs an explicit tick. */
export function ClearSecret({ flag, label, saved }: { flag: string; label: string; saved: boolean }) {
  if (!saved) return null;
  return (
    <label className="flex items-center gap-1.5 text-[11px] text-ink-faint cursor-pointer">
      <input type="checkbox" name="clear_secret" value={flag} className="h-3 w-3 accent-accent rounded" />
      <span>Remove the saved {label} when I save</span>
    </label>
  );
}

const TABS: { key: TabKey; label: string; icon: typeof Clock }[] = [
  { key: "cadence", label: "Automation & Schedule", icon: Clock },
  { key: "wordpress", label: "WordPress Auth & Probe", icon: KeyRound },
  { key: "ai", label: "AI & Limits", icon: Gauge },
  { key: "images", label: "AI Images & VLM", icon: ImageIcon },
  { key: "content", label: "Brand Voice & Content", icon: FileText },
  { key: "seo", label: "SEO Indexing & Alerts", icon: Zap },
];

/** Section tabs. A real tablist: arrow keys move between tabs, Enter/Space activates (CON-14). */
export function SettingsTabNav({ active, onChange }: { active: TabKey; onChange: (t: TabKey) => void }) {
  const move = (from: number, delta: number) => {
    const next = TABS[(from + delta + TABS.length) % TABS.length];
    onChange(next.key);
  };
  return (
    <div role="tablist" aria-label="Site settings sections" className="flex flex-wrap items-center gap-1.5 pt-3">
      {TABS.map((t, i) => {
        const Icon = t.icon;
        const selected = active === t.key;
        return (
          <button
            key={t.key}
            type="button"
            role="tab"
            id={`site-settings-tab-${t.key}`}
            aria-selected={selected}
            aria-controls={`site-settings-panel-${t.key}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(t.key)}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight") {
                e.preventDefault();
                move(i, 1);
              } else if (e.key === "ArrowLeft") {
                e.preventDefault();
                move(i, -1);
              }
            }}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
              selected
                ? "bg-accent text-white font-semibold shadow-xs"
                : "bg-surface/50 text-ink-dim hover:text-ink hover:bg-surface border border-line"
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            <span>{t.label}</span>
          </button>
        );
      })}
    </div>
  );
}

export function CadenceTelemetry({
  frequency,
  cadence,
  automation,
}: {
  frequency: string;
  cadence?: SiteCadenceStatus | null;
  automation: AutomationLevel;
}) {
  const off = automation === "off" || frequency === "manual";
  const canPublishNow = cadence?.can_publish_now ?? true;
  const hoursRemaining = cadence?.seconds_remaining ? Math.round((cadence.seconds_remaining / 3600) * 10) / 10 : 0;
  const nextAllowed = cadence?.next_allowed_at ? fmtDateTimeUtc(cadence.next_allowed_at) : null;
  const lastPublished = cadence?.last_published_at ? fmtDateTimeUtc(cadence.last_published_at) : null;

  return (
    <div className="rounded-xl border border-line bg-surface/30 p-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-line/60">
        <div className="flex items-center gap-2">
          <Clock className="h-4 w-4 text-accent" />
          <h3 className="font-headline text-sm font-semibold text-ink">Publishing status</h3>
        </div>
        <div>
          {off ? (
            <Badge variant="outline" className="font-mono text-xs border-line bg-surface text-ink-dim">
              <Lock className="mr-1 h-3 w-3 text-ink-faint" /> Automation off
            </Badge>
          ) : canPublishNow ? (
            <Badge variant="outline" className="font-mono text-xs border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
              <CheckCircle2 className="mr-1 h-3 w-3 text-emerald-500" /> Can publish now
            </Badge>
          ) : (
            <Badge variant="outline" className="font-mono text-xs border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-400">
              <Clock className="mr-1 h-3 w-3 text-amber-500" /> Next slot in {hoursRemaining}h
            </Badge>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-3">
        <div className="space-y-1">
          <span className="text-[10px] uppercase tracking-wider font-semibold text-ink-faint">Automation</span>
          <p className="font-mono text-xs font-semibold text-ink">{automationLabel(automation)}</p>
          <p className="text-[11px] text-ink-faint">
            {off ? "No schedule" : CADENCE_OPTIONS.find((c) => c.value === frequency)?.label || frequency}
          </p>
        </div>

        <div className="space-y-1">
          <span className="text-[10px] uppercase tracking-wider font-semibold text-ink-faint">
            Last Article Published
          </span>
          <p className="font-mono text-xs font-semibold text-ink truncate" title={cadence?.last_published_title || "None"}>
            {cadence?.last_published_title
              ? `#${cadence.last_published_id}: ${cadence.last_published_title}`
              : "None recorded"}
          </p>
          <p className="text-[11px] text-ink-faint">{lastPublished ? lastPublished : "No post on record"}</p>
        </div>

        <div className="space-y-1">
          <span className="text-[10px] uppercase tracking-wider font-semibold text-ink-faint">
            Next publishing slot
          </span>
          <p className="font-mono text-xs font-semibold text-ink">
            {off ? "When you publish" : nextAllowed ? nextAllowed : "Open now"}
          </p>
          <p className="text-[11px] text-ink-faint">
            {automation === "autopilot"
              ? "Publishes automatically if the quality gate passes"
              : automation === "review"
                ? "Waits for your approval"
                : "You start each step"}
          </p>
        </div>
      </div>
    </div>
  );
}
