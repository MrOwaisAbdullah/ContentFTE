// Pure view model for the Setup checklist (GET /sites/{slug}/setup returns the steps in order).
import type { SiteSetup } from "@/lib/engine";
import type { TabKey } from "./settings-tabs";

export type StepKey = SiteSetup["steps"][number]["key"];
export type StepState = "done" | "next" | "todo" | "optional";

export interface SetupItem {
  key: StepKey;
  state: StepState;
  required: boolean;
  /** One or two words, for the step rail. */
  short: string;
  title: string;
  why: string;
  /** An unfinished step opens the guided setup; a finished one opens its setting. */
  href: string;
  action: string;
}

export interface SetupView {
  items: SetupItem[];
  done: number;
  total: number;
  complete: boolean;
}

/** The settings tab that holds each step; the last step is not a setting. */
export const SETUP_TAB: Record<StepKey, TabKey | null> = {
  connect: "wordpress",
  ai: "ai",
  search: null, // a shared key, not a setting of this site
  voice: "content",
  images: "images",
  automation: "cadence",
  first_article: null,
};

export const isStepKey = (raw: unknown): raw is StepKey => typeof raw === "string" && Object.hasOwn(SETUP_TAB, raw);

export const setupStepHref = (slug: string, key: StepKey) => `/sites/${encodeURIComponent(slug)}/setup?step=${key}`;

export function parseStep(raw: string | undefined, items: SetupItem[]): SetupItem | undefined {
  return items.find((i) => i.key === raw);
}

function copy(key: StepKey, wordpress: boolean): Pick<SetupItem, "short" | "title" | "why" | "action"> {
  switch (key) {
    case "connect":
      return wordpress
        ? {
            short: "Connect",
            title: "Connect your WordPress site",
            why: "Enter your WordPress username and an application password, so finished posts can be sent to your site.",
            action: "Connect WordPress",
          }
        : {
            short: "Connect",
            title: "Connect your website",
            why: "Tell us where to send finished posts. Whoever built the site needs to add a small piece of code first.",
            action: "Connect the website",
          };
    case "ai":
      return {
        short: "AI key",
        title: "Add an AI key",
        why: "The AI service writes the posts. Nothing can be written without a key.",
        action: "Add an AI key",
      };
    case "search":
      return {
        short: "Web search",
        title: "Connect web search for sources",
        why: "Before a post is written, a web search finds real pages it can use and link. Without it, posts have no outside sources.",
        action: "Connect web search",
      };
    case "voice":
      return {
        short: "Voice",
        title: "Describe how your posts should sound",
        why: "Say who reads you and what tone you want, so the posts read like you.",
        action: "Describe your voice",
      };
    case "images":
      return {
        short: "Pictures",
        title: "Choose how your pictures look",
        why: "Pick a style and colours, and make a test picture to see the result.",
        action: "Choose a look",
      };
    case "automation":
      return {
        short: "Schedule",
        title: "Choose what runs automatically",
        why: "Decide how much is done for you and how often.",
        action: "Choose",
      };
    case "first_article":
      return {
        short: "First article",
        title: "Write your first article",
        why: "Create one post to check that everything works.",
        action: "Write an article",
      };
  }
}

/** Exactly one unfinished step is "next": the first required one, otherwise the first optional one. */
export function setupView(setup: SiteSetup, slug: string): SetupView {
  const next = setup.steps.find((s) => !s.done && s.required) ?? setup.steps.find((s) => !s.done);
  const wordpress = setup.site_type === "wordpress";
  const site = encodeURIComponent(slug);
  const items = setup.steps.map((s): SetupItem => {
    const tab = SETUP_TAB[s.key];
    return {
      key: s.key,
      required: s.required,
      state: s.done ? "done" : s === next ? "next" : s.required ? "todo" : "optional",
      href:
        s.key === "first_article"
          ? `/articles/new?site=${site}`
          : !s.done
            ? setupStepHref(slug, s.key)
            : tab
              ? `/sites/${site}/settings?tab=${tab}`
              : "/engine",
      ...copy(s.key, wordpress),
    };
  });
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
