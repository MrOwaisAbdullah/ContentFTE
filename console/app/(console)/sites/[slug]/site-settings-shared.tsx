"use client";

// Shared pieces of the site settings tabs, split out of site-cadence-settings.tsx (CON-12):
// option lists, the secret clear checkbox, the section tab nav and the cadence telemetry card.
import { automationLabel, type AutomationLevel } from "@/lib/automation";
import { CheckCircle2, Clock, FileText, Gauge, Globe, ImageIcon, KeyRound, Lock, Zap } from "lucide-react";
import type { SiteCadenceStatus } from "@/lib/engine";
import { Badge } from "@/components/ui/badge";
import { fmtDateTimeUtc } from "@/lib/format";
import { SETTINGS_TABS, type TabKey } from "./settings-tabs";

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
  { value: "stock_first", label: "Stock Photos First (Recommended)", sub: "Real photos first, AI diagrams when none fit" },
  { value: "ai_first", label: "AI images first", sub: "AI images first, stock photos if that fails" },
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

const TABS: Record<TabKey, { label: string; icon: typeof Clock }> = {
  cadence: { label: "Schedule & automation", icon: Clock },
  wordpress: { label: "WordPress", icon: Globe },
  ai: { label: "AI key & limits", icon: Gauge },
  images: { label: "Images", icon: ImageIcon },
  content: { label: "Brand voice", icon: FileText },
  seo: { label: "Search & alerts", icon: Zap },
  keys: { label: "API keys", icon: KeyRound },
};

/** Section tabs. A real tablist: arrow keys, Home and End move between tabs (CON-14). */
export function SettingsTabNav({
  active,
  onChange,
  wordpress,
}: {
  active: TabKey;
  onChange: (t: TabKey) => void;
  wordpress: boolean;
}) {
  const move = (to: number) => {
    const next = SETTINGS_TABS[(to + SETTINGS_TABS.length) % SETTINGS_TABS.length];
    onChange(next);
    document.getElementById(`site-settings-tab-${next}`)?.focus();
  };
  return (
    <div role="tablist" aria-label="Site settings sections" className="flex flex-wrap items-center gap-1.5">
      {SETTINGS_TABS.map((key, i) => {
        const Icon = TABS[key].icon;
        const selected = active === key;
        return (
          <button
            key={key}
            type="button"
            role="tab"
            id={`site-settings-tab-${key}`}
            aria-selected={selected}
            aria-controls={`site-settings-panel-${key}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(key)}
            onKeyDown={(e) => {
              const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: SETTINGS_TABS.length - 1 }[e.key];
              if (to === undefined) return;
              e.preventDefault();
              move(to);
            }}
            className={`touch-h flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-all ${
              selected
                ? "bg-accent font-semibold text-white shadow-xs"
                : "border border-line bg-surface/50 text-ink-dim hover:bg-surface hover:text-ink"
            }`}
          >
            <Icon className="h-3.5 w-3.5" aria-hidden />
            <span>{key === "wordpress" && !wordpress ? "Site address" : TABS[key].label}</span>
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
  personApproves = true,
}: {
  personApproves?: boolean;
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
              <Clock className="mr-1 h-3 w-3 text-amber-500" /> Next slot in {hoursRemaining >= 48 ? `${Math.round(hoursRemaining / 24)} days` : `${hoursRemaining}h`}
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
            Last article published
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
              ? personApproves
                ? "Publishes on schedule once you approve"
                : "Approves and publishes posts that pass every check"
              : automation === "review"
                ? "Waits for your approval"
                : "You start each step"}
          </p>
        </div>
      </div>
    </div>
  );
}
