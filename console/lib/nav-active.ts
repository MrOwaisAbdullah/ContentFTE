// Pure route matching for the sidebar. Kept free of React so tests can import it.

/**
 * Returns the nav href that should be highlighted for `pathname`.
 * The longest matching href wins, so /articles/keywords is not /articles.
 * "/" only matches the home page itself.
 */
export function matchNavHref(pathname: string, hrefs: readonly string[]): string {
  if (pathname === "/users" || pathname.startsWith("/users/")) return "/users";
  let best = "";
  for (const href of hrefs) {
    const hit =
      href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
    if (hit && href.length > best.length) best = href;
  }
  return best;
}
