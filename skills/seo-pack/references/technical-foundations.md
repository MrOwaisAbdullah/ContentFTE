# Technical Foundations

Content is wasted on a broken site. Fix the foundation first: **don't sprint before you can crawl — or be crawled.**

## Crawlability → indexation → structure
- Audit in this order: can crawlers reach the pages? Are they indexed? Is the structure sane (≤3 clicks, no orphan clusters)?
- **Rule:** No content production until crawlability, indexation, and site structure pass. Content on an uncrawlable site is invisible work.

## Core Web Vitals
- LCP, INP, CLS within **"Good"** thresholds on the pages that matter (templates first, then top-traffic pages):
  - **LCP ≤ 2.5 s**, **INP ≤ 200 ms**, **CLS ≤ 0.1**, measured at the **75th percentile** of page loads.
- Prefer **field data** (CrUX / PageSpeed Insights field section) over lab-only scores. INP replaced FID in March 2024.
- **Measured:** `lib/pagespeed.py` reads PageSpeed Insights field data (lab as a fallback) for each site's home page weekly and reports any metric that is not good. Per-article measurement is not built.
- **Why:** Core Web Vitals are a real but relatively light ranking signal; page experience still matters most alongside intent match and useful content. Don't sacrifice content quality chasing 100s.

## XML sitemaps
- Clean sitemap(s), submitted to Google Search Console and Bing Webmaster Tools. No 404s, no noindexed URLs in the sitemap.
- Split by type (posts, pages) when the site grows.

## IndexNow + Bing Webmaster Tools
- On every publish/update: optionally notify IndexNow **and** submit via Bing Webmaster Tools URL submission API.
- **Why:** IndexNow notifies participating engines (Bing and other IndexNow participants) instantly. **Google does not use IndexNow.** For Google, rely on XML sitemaps, internal links, and Search Console; don't claim an IndexNow ping accelerates Google crawling.

## Standard data quartet
- **GSC + GA4 + PageSpeed + CrUX** — the four APIs every site gets wired to. Rankings, behavior, lab performance, field performance.
- **Why:** One dashboard can mislead; four cross-check each other.

## Slugs & duplicates
- **Slug collisions:** check before publish; never silently overwrite. Collided slug → suffix or merge decision, logged.
- **Duplicate prevention:** check new content against the corpus on three axes — URL, title, vector similarity. Near-duplicate → merge/differentiate decision (see keyword-strategy cannibalization).
- **Why:** Duplicate and collided URLs are among the quietest traffic killers in multi-client engines.

---

> **Radar notes, October to December 2026.** Merged 2026-12-22. The claims and dates below have NOT been verified against their sources, and the engine does not enforce them unless a rule above says so. Where a note disagrees with the text above, the text above wins.

## Lab score versions (Nov 2026)
- **Lab scores (Nov 2026):** PageSpeed Insights now runs Lighthouse 13.6.0 — record the Lighthouse version with every lab score and compare only within the same version. Field data (CrUX) is the stable comparator; lab scores shifted for JS-heavy sites under 13.6.0.

## PDF selectability check
- Google converts PDFs to HTML for indexing, follows their links, and can cite them in AI Mode (Mueller + Splitt, Oct 2026) — but **only if the text is selectable**. Scanned-image PDFs are invisible.
- **Rule:** every PDF on the site must pass the selectability test (can you select and copy text?). Scanned PDFs get OCR'd or replaced with HTML. HTML remains the preferred format — PDFs are a secondary citable asset, not the primary page.
- **Why:** An unselectable PDF is a dead asset for both search and AI citations.

## Downtime checklist (Oct 2026)
- Google (Search Central + Mueller, Oct 21): during server downtime, serve **503 from outside PHP** — CDN/DNS level, not the app server — so the error page itself can't fail with the app.
- **Rules:** keep robots.txt reachable during downtime; add a `Retry-After` header; never serve a 200 error page (Google will index it); never 503 for more than **1–2 days** or URLs start dropping from the index.
- **Why:** A mishandled outage turns a day of downtime into months of lost rankings.

## Image formats
- **JPEG XL is not supported** in Google Images / Discover previews (Mueller, Oct 2026). Ship **JPEG, PNG, or WebP only** for any image meant to surface in Google surfaces.
- **Why:** A format Google can't preview is a format that can't earn image-search traffic.

## Only index content meant for Search (Nov 2026)
- Google's spam guide (Oct 26 doc change): **only index content meant for Search** — share pages, print views, and other utility pages should be **noindexed or crawl-blocked**, not left indexable. No enforcement change was stated.
- **Rule:** the publish pipeline checks for utility/share/print URL patterns and applies noindex or a robots block before publish.
- **Scope widened Oct 26:** Google's UGC spam guidance now also covers shared chats, generated pages, and web apps that mint public URLs — same noindex/crawl-block treatment.
- **Why:** indexable utility pages dilute crawl budget and site-quality signals with pages no searcher should ever land on.

## Rank-tracker data is unreliable (Nov 2026)
- Semrush confirmed Oct 27 (Ahrefs/Nozzle data): scraped SERP and rank-tracker data has been **poisoned since Sept 2026** — tracker movement may be noise, not signal.
- **Rule:** never act on tracker movement alone. Verify against Search Console before triggering refreshes, decay responses, or client reporting.
- **Why:** reacting to fake rank drops burns revision budget and can trigger changes to pages that were never actually losing.
- **GSC clicks are unreliable in bot waves (Nov 2026):** Oct 31–Nov 2 sites saw 2–6.5x GSC click spikes with impressions flat — positions 12–54 at 45–100% CTR, desktop, synthetic query fan-out clusters (Haynes + Hawkins + Gabe). **Filter:** check by Page, look at the Device: Mobile trendline, filter Pages by Position > 10 — a spike with flat impressions on desktop positions 12+ at near-100% CTR is bots, not humans.
- **Mechanisms (Nov 2026):** one-word SERPs (SE Ranking, 10k keywords: 84% of flagged cases were unrelated one-word listings, 96.5% at position 9+) and Google throttling goto-link resolution (~50% resolved). Nozzle: impacted SERPs rose 1.5% (mid-Oct) → 7.6% (week of Oct 26). **Verify:** compare the stored URL vs the redirect target, and cross-check against GSC.
- **Sign-in wall past position 30 (Dec 2026):** rank-check tools hit a Google sign-in wall for positions beyond 30 from Dec 16, partially restored Dec 17 — positions >30 in December reports may be **frozen, not real**. Treat deep-position movement in that window as unverified until re-checked against GSC.

## Redirects (Nov 2026)
- Google (Illyes + Prommawin, Non-Canonical Cabinet): both 301 and 302 cluster for dedup, but **only 301 transfers ranking signals** and sets the canonical. 308/307 are the modern equivalents (preserve POST data). Prefer server-side redirects over JS or meta-refresh.
- **Rule:** permanent moves use 301 (or 308); temporary moves use 302 (or 307). Never use JS/meta-refresh for a redirect that matters.
- **Why:** a 302 where a 301 belonged silently strands the ranking signals on the old URL.

## Crawled – currently not indexed (Nov 2026)
- Google rewrote the help doc Nov 3: "Crawled – currently not indexed" is **common and not necessarily an issue** — it does not by itself mean the page is low quality. Use URL Inspection for important pages; a new sitewide indexing-bug report form exists.
- **Related:** Google can temporarily protect important 4xx URLs from deindexing (Illyes, Nov 2026).
- **Rule:** triage "crawled, not indexed" by page importance, not by count — important pages get URL Inspection; the long tail is expected noise.

## CDN migration checklist (Nov 2026)
- Search Central blog Nov 11 (Cherry/Gary): fast edge responses **raise crawl capacity**; a cold cache means every first crawl is a cache miss hitting origin — **pre-warm caches** before and during migration. Blanket WAF/CAPTCHA bot protection blocks Googlebot — **exempt verified bots**. 429/503 brakes max **1–2 days**.
- **Rule:** any CDN migration or WAF change gets this checklist before go-live; a bot-blocking misconfiguration during migration is a self-inflicted deindexing.
- **Why:** migrations fail on crawl capacity, not on DNS.

## Security monitoring via Search Console (Nov 2026)
- FBI FLASH (Nov 16, 2026): Gootloader SEO poisoning — 1,000+ infected WordPress sites, 216 domains, $28M+ ransomware, using low-competition legal phrases as lures on compromised sites.
- **Rule:** use GSC as an early-warning system for compromise: unfamiliar queries the site suddenly ranks for, sudden spikes in indexed pages, or a manual action = investigate for infection before doing anything else.
- **Why:** SEO poisoning shows up in Search Console before it shows up anywhere else.

## WordPress 7.2 pre-upgrade checklist (Dec 2026)
- WordPress 7.2 shipped **Dec 8, 2026** with the `/random/` redirect (302 to a random published post) **on by default**. The Secrets API was pulled; AI read-only abilities were added.
- **Rule:** before any client-site upgrade to 7.2 — disable `/random/` via the `wp_enable_random_content_redirect` filter, or set `'randomable' => false` on restricted post types; purge cache after upgrade; verify no restricted content is reachable via the redirect.
- **Why:** a default-on random redirect can surface restricted or draft-adjacent content and pollutes crawl paths.

## 404/410 guidance (Nov 2026)
- Google (Nov 27, 2026): **410s are crawled less often than 404s** but treated the same for indexing. Do not block 404 URLs in robots.txt. Remove removed URLs from sitemaps — but sitemap omission does not prevent crawling/indexing if the URL is linked (use noindex for that). 404s don't meaningfully consume crawl budget.
- **Rule:** deliberate removals return 410; accidental 404s get fixed or redirected; never robots-block a 404 to "clean it up."
