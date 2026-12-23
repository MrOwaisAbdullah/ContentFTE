// Pure view model for the Setup checklist (GET /sites/{slug}/setup returns the steps in order).
import type { SiteSetup } from "@/lib/engine";

export type StepKey = SiteSetup["steps"][number]["key"];
export type StepState = "done" | "next" | "todo" | "optional";

export interface SetupItem {
  key: StepKey;
  state: StepState;
  required: boolean;
  title: string;
  why: string;
  href: string;
  action: string;
}

export interface SetupView {
  items: SetupItem[];
  done: number;
  total: number;
  complete: boolean;
}

function copy(key: StepKey, slug: string, wordpress: boolean): Omit<SetupItem, "key" | "state" | "required"> {
  const site = encodeURIComponent(slug);
  const tab = (t: string) => `/sites/${site}/settings?tab=${t}`;
  switch (key) {
    case "connect":
      return wordpress
        ? {
            title: "Connect your WordPress site",
            why: "Enter your WordPress login details so finished posts can be sent to your site.",
            href: tab("wordpress"),
            action: "Connect WordPress",
          }
        : {
            title: "Add the site address",
            why: "Enter the web address of your site so we know where posts belong.",
            href: tab("wordpress"),
            action: "Add the address",
          };
    case "ai":
      return {
        title: "AI key",
        why: "Add a key for the AI service, because nothing can be written without one.",
        href: tab("ai"),
        action: "Add an AI key",
      };
    case "voice":
      return {
        title: "Brand voice",
        why: "Describe how your posts should sound, so they read like you.",
        href: tab("content"),
        action: "Describe your voice",
      };
    case "automation":
      return {
        title: "Choose what runs automatically",
        why: "Decide how much is done for you and how often.",
        href: tab("cadence"),
        action: "Choose",
      };
    case "first_article":
      return {
        title: "Write your first article",
        why: "Create one post to check that everything works.",
        href: `/articles/new?site=${site}`,
        action: "Write an article",
      };
  }
}

/** Exactly one unfinished step is "next": the first required one, otherwise the first optional one. */
export function setupView(setup: SiteSetup, slug: string): SetupView {
  const next = setup.steps.find((s) => !s.done && s.required) ?? setup.steps.find((s) => !s.done);
  const wordpress = setup.site_type === "wordpress";
  const items = setup.steps.map((s): SetupItem => ({
    key: s.key,
    required: s.required,
    state: s.done ? "done" : s === next ? "next" : s.required ? "todo" : "optional",
    ...copy(s.key, slug, wordpress),
  }));
  const done = setup.steps.filter((s) => s.done).length;
  return { items, done, total: setup.steps.length, complete: done === setup.steps.length };
}

/** One line for the sites list: finished means every required step is done. */
export function setupSummary(setup: SiteSetup, slug: string): { finished: boolean; text: string } {
  const missing = setupView(setup, slug).items.filter((i) => i.required && i.state !== "done");
  return missing.length === 0
    ? { finished: true, text: "Finished" }
    : { finished: false, text: `Next: ${missing[0].title}` };
}
