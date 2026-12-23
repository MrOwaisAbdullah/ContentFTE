// The settings page tabs. Shared by the page, the tab bar and the save action (which only redirects to these).
export const SETTINGS_TABS = ["cadence", "wordpress", "ai", "images", "content", "seo", "keys"] as const;
export type TabKey = (typeof SETTINGS_TABS)[number];

export function parseTab(raw: unknown): TabKey | undefined {
  return (SETTINGS_TABS as readonly string[]).includes(String(raw)) ? (raw as TabKey) : undefined;
}

/** Without a valid ?tab=, a WordPress site that is not connected yet opens on the connection. */
export function defaultTab(siteType: string, connected: boolean): TabKey {
  return siteType === "wordpress" && !connected ? "wordpress" : "cadence";
}
