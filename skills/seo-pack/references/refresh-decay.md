# Refresh & Decay

## Refresh protocol
- **Default: update in place.** Improve the existing URL, preserve its history, and revalidate. `lib/decay.refresh_policy()` defaults to `in_place`.
- **Minor refresh** (stats stale, new section, light rewrite): update in place. Bump `dateModified` (and the visible "Updated" date) **only if the content changed substantively** — not for typo/whitespace edits.
- **Major refresh** (the core intent has shifted so the old URL cannot serve it, or the page cannot be salvaged): create a **new URL** and **301** the old one. This is the exception, not the default.
- **Why:** New URLs throw away accumulated signals unless the intent genuinely changed. Wrong choice wastes effort. `lib/decay.classify_refresh` routes only intent shift / big quality gap to major; otherwise in-place.

## GSC decay loop
- **Tactic:** Monitor Search Console per page. **>30% click decay over 90 days** triggers a refresh brief automatically.
- **Why:** Decay is an early indicator you can act on; waiting for "traffic dropped" post-mortems loses months.
- **ContentFTE wiring:** `scripts/decay_job.py` emits refresh briefs; the brief agent picks the in-place vs major route.

## dateModified bumps
- Update `dateModified` and the visible date **only after a substantive content change**. Log what changed in the refresh notes/edit log.
- **Why:** Changing dates without materially changing the content is explicitly warned against by Google's helpful-content guidance; honest dates also matter for recency signals.
- **Gate:** The engine flags a date change when there is no substantive content diff (`lib/freshness.py`, `lib/quality_gate.py`).

## SEO drift snapshots
- **Tactic:** Snapshot rankings, indexed pages, and key on-page facts on a schedule; diff baseline vs current.
- **Why:** Catches silent regressions (lost schema, dropped pages, title rewrites) before they cost quarters.

## Recency as citation factor
- LLMs and searchers often prefer current sources. A current page with 2026 data can beat an older page for citations.
- **Rule:** Date-sensitive claims (stats, pricing, "best" lists) get a refresh SLA: review every 6–12 months. Never change dates without updating the underlying facts.
- **Superseded (2026-12-21):** "Refreshes routinely double traffic" was anecdotal/unsourced. Refresh because the content is stale or losing relevance, not because a doubling is guaranteed.

## Search Console: the measurement of record
- **Performance reports:** Track queries/pages/impressions/CTR and click decay over the 90-day window. Use the **Generative AI performance report (Search)** where available in Search Console for AI-feature impressions/clicks (availability varies; Google help page linked in the skill changelog).
- **Query mining:** Monthly, find impression-earning queries with no target page or weak CTR → propose ledger additions or new sections.
- **Index coverage:** Watch unindexed/crawled-not-indexed/excluded pages; check sitemap status and canonical selection.
- **Refresh SLA:** Link decay alerts, stale dates, and content-review dates into the refresh brief workflow; verify post-refresh indexing and re-check metrics after 30/60 days.
