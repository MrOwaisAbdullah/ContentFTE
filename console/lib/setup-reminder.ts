// The "finish setting up" line above the pages: which site it is about, and where it stays quiet. Pure.
import { siteInPath } from "./site-memory";

export interface UnfinishedSite {
  slug: string;
  name: string;
  done: number;
  total: number;
  /** The first step that is still needed. */
  next: string;
  href: string;
}

/** Pages that already show the setup, or are part of it. */
const QUIET = new Set(["/", "/sites", "/sites/new"]);

/** The reminder for this page: the shown site when it is unfinished, or the first unfinished one of all sites. */
export function reminderFor(pathname: string, shown: string, unfinished: UnfinishedSite[]): UnfinishedSite | null {
  if (QUIET.has(pathname)) return null;
  // An article has its own next step at the top: one thing to do at a time.
  if (/^\/articles\/\d+$/.test(pathname)) return null;
  // A site's own page has the checklist, and its setup guide is where the reminder leads.
  if (siteInPath(pathname) && !pathname.endsWith("/settings")) return null;
  return (shown ? unfinished.find((s) => s.slug === shown) : unfinished[0]) ?? null;
}
