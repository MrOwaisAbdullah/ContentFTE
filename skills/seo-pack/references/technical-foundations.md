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
