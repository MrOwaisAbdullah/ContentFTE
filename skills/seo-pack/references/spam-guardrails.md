# Spam Guardrails (pre-publish gate)

Use this checklist before approving or publishing at scale. The goal is to avoid patterns Google's spam policies explicitly name — especially scaled content abuse, site reputation abuse, link schemes, and review manipulation — while keeping genuinely useful first-party content.

## Checklist
- **Scaled content abuse:** Are we mass-producing pages (especially near-duplicate templates or one-question PAA pages) primarily to rank for variations, with little value per page? If yes, stop, merge, or improve. Every page needs its own reason to exist.
- **PAA atomisation:** Does each atomised page pass the value test (own unique data/example/angle, distinct intent)? Are we within the weekly and per-cluster caps? Otherwise answer on the parent page / merge.
- **Programmatic pages:** Does every page have unique data (`unique_data`/original data evidence)? The eval gate must block programmatic pages without it.
- **Publishing-rate cap:** Is the site within its configured per-site publishing-rate cap (separate from posting cadence)? Do not burst programmatic pages past the cap.
- **Site reputation abuse:** Is content genuinely first-party and controlled by us, not rented space on high-authority third-party platforms published mainly to exploit their ranking signals? Avoid parasite-SEO arrangements.
- **Expired domains / churn:** Are we using expired/dropped domains or site repurposing to manipulate rankings? Forbidden.
- **Link schemes:** No paid link networks, PBNs, link exchanges, or keyword-stuffed paid guest posts. Editorial outreach/expert quotes/podcast mentions are fine.
- **Self-promotional lists:** "Best X for Y" lists naming the client must include disclosure, comparable options, real evidence, competitor links, neutral tone, and current facts. Otherwise they are undisclosed promotion and must not publish.
- **Review integrity:** No fake reviews, review gating, or undisclosed incentives.
- **AI content:** Human-reviewed, fact-checked, not mass-produced, accurate on YMYL topics (see `ai-content-policy.md`).
- **Indexing:** No black-hat indexing/cloaking/doorway pages; IndexNow/Bing only reaches participating engines (Google does not use IndexNow).
- **Experience claims:** Backed by owner evidence/voice notes; no invented authorship or tests.
- **Technical:** No hidden text, sneaky redirects, or scraped/spun content.

## Verification notes
- Google's spam policies were rechecked 2026-12-21: `https://developers.google.com/search/docs/essentials/spam-policies`, AI/generative content guidance `https://developers.google.com/search/docs/fundamentals/using-gen-ai-content`, and review-content guidance `https://developers.google.com/search/docs/specialty/ecommerce/write-high-quality-reviews` (the latter requires ranked lists to stand alone, cover comparable options, explain best-for, and include first-hand evidence). There is no explicit blanket ban on self-promotional lists, but disclosure and standalone value are still required by this pack and the gate.
