// The name a person gave a site, for text on screen. The short ID stays in addresses.

export type SiteNames = Record<string, string>;

export function siteNames(sites: readonly { slug: string; name?: string | null }[]): SiteNames {
  return Object.fromEntries(sites.map((s) => [s.slug, s.name?.trim() || s.slug]));
}

/** The ID itself when the site is not known (a failed load, a deleted site). */
export function nameOf(names: SiteNames, slug: string): string {
  return names[slug] || slug;
}
