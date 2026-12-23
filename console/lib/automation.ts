// One "what runs on its own?" choice for a site, instead of four switches that overlap.
//
// The engine's scheduler (lib/scheduler.py) acts on a site only when ALL of these line up:
//   settings.scheduler.enabled === true        -> it touches the site at all
//   posting_frequency !== "manual"             -> it is not told to skip
//   auto_publish && !require_approval          -> it may approve (through the quality gate) and publish
// The console used to show require_approval, auto_publish and a "manual" frequency as separate controls and had no
// control for scheduler.enabled at all, so "autonomous" could be ticked and nothing would ever happen. A level
// writes every one of those keys together, so the console and the scheduler can no longer disagree.

export const AUTOMATION_LEVELS = ["off", "review", "autopilot"] as const;
export type AutomationLevel = (typeof AUTOMATION_LEVELS)[number];

export const AUTOMATION_OPTIONS: { value: AutomationLevel; label: string; sub: string }[] = [
  {
    value: "off",
    label: "Off",
    sub: "Nothing runs by itself. You generate, approve and publish each article.",
  },
  {
    value: "review",
    label: "Write drafts for review",
    sub: "On your posting schedule, drafts are written from your briefs. You approve and publish them.",
  },
  {
    value: "autopilot",
    label: "Autopilot",
    sub: "Writes drafts and publishes approved posts on your schedule. You approve each post, or let posts that pass every check be approved for you.",
  },
];

type Settings = Record<string, unknown> | null | undefined;

/** The level a site's stored settings amount to (what the scheduler will actually do). */
export function automationOf(settings: Settings): AutomationLevel {
  const s = (settings ?? {}) as Record<string, unknown>;
  const sched = s.scheduler as Record<string, unknown> | undefined;
  if (!sched || sched.enabled !== true || s.posting_frequency === "manual") return "off";
  const requireApproval = s.require_approval === undefined ? true : Boolean(s.require_approval);
  return Boolean(s.auto_publish) && !requireApproval ? "autopilot" : "review";
}

export function parseAutomation(raw: unknown): AutomationLevel | undefined {
  const v = String(raw ?? "").trim();
  return (AUTOMATION_LEVELS as readonly string[]).includes(v) ? (v as AutomationLevel) : undefined;
}

/**
 * The settings patch for a level. `scheduler` is a group, so the engine merges it key-by-key and a stored
 * `buffer` survives. "off" keeps approval on, so a manual publish still needs an approval first.
 */
export function automationSettings(level: AutomationLevel): {
  scheduler: { enabled: boolean };
  require_approval: boolean;
  auto_publish: boolean;
} {
  return {
    scheduler: { enabled: level !== "off" },
    require_approval: level !== "autopilot",
    auto_publish: level === "autopilot",
  };
}

export function automationLabel(level: AutomationLevel): string {
  return AUTOMATION_OPTIONS.find((o) => o.value === level)?.label ?? level;
}
