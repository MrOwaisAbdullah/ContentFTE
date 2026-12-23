// The site picked in the top bar, remembered while the operator moves around.
//
// `?site=` in the address stays the source of truth for a page. The cookie only fills it in when a link has none:
// middleware.ts adds it on the pages below, so a link that forgets the site no longer resets the filter.
//   ?site=acme  show acme (and remember it)
//   ?site=      show every site (and forget)
//   no ?site    use the remembered site
// Pure functions only: this file is used by the middleware, the shell and the tests.

export const SITE_COOKIE = "console_site";

/** Pages that show one site or all of them. Exact paths: a detail page such as /articles/12 has its own site. */
const SCOPED = new Set([
  "/",
  "/articles",
  "/articles/new",
  "/articles/keywords",
  "/articles/research",
  "/articles/briefs",
  "/approvals",
  "/publish",
  "/insights",
  "/logs",
]);

export const isScopedPath = (pathname: string): boolean => SCOPED.has(pathname);

export const isSiteSlug = (value: string | null | undefined): value is string =>
  /^[a-z0-9][a-z0-9_-]{0,99}$/i.test(value ?? "");

/** The site to add to a request that has none, or "" to leave the request alone. */
export function siteToAdd(pathname: string, params: URLSearchParams, remembered: string | undefined): string {
  if (!isScopedPath(pathname) || params.has("site") || !isSiteSlug(remembered)) return "";
  return remembered;
}

/** The site whose own page is open (/sites/acme, /sites/acme/settings), or "". */
export function siteInPath(pathname: string): string {
  const match = /^\/sites\/([^/]+)/.exec(pathname);
  if (!match || match[1] === "new") return "";
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return "";
  }
}

/** The site the top bar should show for this address. */
export function shownSite(pathname: string, params: URLSearchParams, remembered: string): string {
  return siteInPath(pathname) || (params.get("site") ?? remembered);
}

/** Where picking `slug` ("" = all sites) in the top bar should lead. */
export function switchSiteHref(pathname: string, params: URLSearchParams, slug: string): string {
  const own = siteInPath(pathname);
  if (own) {
    if (!slug) return "/sites";
    const rest = pathname.split("/").slice(3).join("/");
    const query = params.toString();
    return `/sites/${encodeURIComponent(slug)}${rest ? `/${rest}` : ""}${rest && query ? `?${query}` : ""}`;
  }
  // An article belongs to one site, so switching from it opens the article list of the chosen site.
  if (pathname.startsWith("/articles/") && !isScopedPath(pathname)) return `/articles?site=${encodeURIComponent(slug)}`;
  const next = new URLSearchParams(params);
  next.delete("offset"); // page 3 of one site is not page 3 of another
  next.set("site", slug);
  return `${pathname}?${next}`;
}

/** A sidebar link with the site kept, for the pages that use it. */
export function withSite(href: string, site: string): string {
  if (!site || !isScopedPath(href.split("?")[0])) return href;
  return `${href}${href.includes("?") ? "&" : "?"}site=${encodeURIComponent(site)}`;
}
