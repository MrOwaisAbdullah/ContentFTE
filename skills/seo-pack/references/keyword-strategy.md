# Keyword Strategy

## Compact Keywords (BOFU pages)
- **Tactic:** Target purchase-intent phrases with a tight page (~400–500 words is a starting guide), exact-intent H1/title, and direct CTA. Less competition and fewer backlinks needed than generic informational topics.
- **Why:** High-intent searches often have thin, weak SERPs; a specific, complete page can beat a generic long guide. Match intent rather than a word count — word count is not a ranking factor.
- **Patterns:** `"best X for Y"`, `"cheapest X"`, `"X vs Y"`, `"X without Z"`, `"[solution] for [niche]"` (e.g. "CRM for dental clinics").
- **Rule:** One intent per page. Each programmatic page needs its own **unique data** (pricing, examples, screenshots, local facts) — no template-stuffed boilerplate.
- **Superseded (2026-12-21):** "tested average ~415 words" was anecdotal; do not present it as a measured norm.
- **ContentFTE wiring:** Service/location pages use this format. Programmatic pages require unique-data metadata and pass the eval gate; publishing-rate caps apply per site.

## Intent templates
- **Tactic:** Brief agent picks the article template by search intent: how-to, comparison, listicle, landing, definition, review.
- **Why:** Intent-template mismatch is a common reason good content underranks.
- **ContentFTE wiring:** Brief selects template; templates versioned alongside this pack.

## Cannibalization detection
- **Tactic:** Before writing on a keyword, check the corpus for *intent overlap* — not just duplicate text, but two pages that would compete for the same query.
- **Rule:** Similarity + intent-overlap check → decision: **write / merge / differentiate**. Never publish two pages targeting one intent.
- **ContentFTE wiring:** JEV triage lane runs this check on every new brief.

## Semantic clustering → hub-and-spoke
- **Tactic:** Seed keyword → SERP-based semantic clustering → hub page + spoke pages, deliberately interlinked.
- **Why:** Topical authority compounds — clusters can rank for related queries.
- **ContentFTE wiring:** Cluster plan decides *which* pages get generated; programmatic templates decide *how*.

## Programmatic page planning
- **Tactic:** Generate similar pages (locations, comparisons, use-cases) from one template — but each page must carry unique data (local stats, real examples, verified facts).
- **Why:** Scale without tripping thin-content/scaled-content filters.
- **Rule (enforced):** Unique data per page is enforced at eval/approval: programmatic pages without `unique_data` (or equivalent original-data evidence) fail the quality gate. A per-site publishing-rate cap limits bursts of programmatic pages (separate from posting cadence).
- **ContentFTE wiring:** Programmatic engine sits under the cluster plan.

## Site keyword ledger (campaign memory)
- **Tactic:** Every site keeps a keyword ledger: keyword, intent, volume, difficulty, priority score, cluster, status (`researched → approved → queued → briefed → drafted → published → ranking → won | lost | retired`), target URL, research snapshot, review date (30/60 days).
- **Rule:** Briefs may only pull from `approved`/`queued` rows. No ledger row, no brief — kills random one-off topics.
- **Priority:** `(volume × intent_value × winnability) / difficulty`. Engine works the highest-scoring queued keyword next.
- **Lifecycle:** Rank tracking writes back `won`/`lost`; lost keywords auto-generate refresh briefs, won keywords free their slot. Every 30/60 days the operator reviews: retire winners and dead keywords, approve the next batch. History is kept — never blindly re-target a loser.
- **Cluster coverage:** Track published-pages ÷ cluster-keywords per cluster, not just single-keyword wins.
- **Query mining:** Monthly Search Console scan for impression-earning queries with no targeting page → suggested ledger additions.
- **ContentFTE wiring:** The ledger is the campaign's memory; the calendar view (keyword → week) is the Phase 1 operator view and Phase 2 customer feature.

---

> **Radar notes, October to December 2026.** Merged 2026-12-22. The claims and dates below have NOT been verified against their sources, and the engine does not enforce them unless a rule above says so. Where a note disagrees with the text above, the text above wins.

## Clustering, not competition (Nov 2026)
- **Reframe (Nov 2026, Google):** "cannibalization" is a misconception — Google clusters near-duplicate pages and picks one canonical. The real check is a **clustering/canonical guard**: make sure the page you intend is the one Google selects as canonical for the query.
