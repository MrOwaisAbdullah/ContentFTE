# Meta & Indexing

## Title and meta description
- **Title tag:** unique per page; front-load the primary topic where natural (guideline, not a hard rule). Google may rewrite titles, so don't over-optimize character counts; pixel width matters more than characters.
- **Meta description:** ~150–160 characters is a practical guide, not a limit. Write a specific, benefit-led summary of the page that earns clicks; each page should have a unique description. Google may generate its own snippet from page content if the description is poor or irrelevant.
- **ContentFTE wiring:** Article meta stores title/meta title/meta description; publish paths send them to WP/custom/Sanity. Missing/weak meta is a warning, not a spam tactic.

## Canonical URLs
- One canonical URL per piece of content. Use an absolute, self-referencing canonical on normal pages; strip tracking parameters from canonical links.
- When syndicating, point the canonical to the original or use appropriate cross-domain canonicals; do not point unrelated pages to the same canonical.
- After redirects/URL changes, update internal links and canonicals to the final URL.

## Robots and snippet controls
- Avoid accidental `noindex` on pages meant to rank; check robots meta directives before/after deploy.
- Use snippet controls (e.g., `nosnippet`, `max-snippet`, `data-nosnippet`) only deliberately; `noarchive`/`nofollow` where needed. Do not block CSS/JS/images required for rendering if you want the page fully understood.
- `robots.txt` controls crawling, not indexing; use noindex to keep pages out of results.

## Pagination
- Make paginated archive pages crawlable with clear links; self-canonical each paginated page rather than pointing all pages to page 1. Don't noindex page 2+ if you want those items discovered through that path.
- Provide a clear path to deeper pages via hub links and sitemaps.

## Hreflang (only when multilingual)
- Use `hreflang` only on true language/region variants; each variant references all others and itself symmetrically (HTML link tags, sitemaps, or headers).
- Include `x-default` for a global/fallback page. Don't use hreflang for same-language regional duplicates unless the content is actually localized.

## XML sitemaps and indexing checks
- Keep sitemaps current, free of 404/noindex URLs, and submitted to Search Console and Bing Webmaster Tools.
- Use Search Console index coverage and URL inspection to verify new pages; IndexNow/Bing submission reaches participating engines (not Google).
