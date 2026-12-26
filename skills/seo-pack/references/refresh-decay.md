# Refresh & Decay

## Refresh protocol
- **Default: update in place.** Improve the existing URL, preserve its history, and revalidate. `lib/decay.refresh_policy()` defaults to `in_place`.
- **Minor refresh** (stats stale, new section, light rewrite): update in place. Bump `dateModified` (and the visible "Updated" date) **only if the content changed substantively** — not for typo/whitespace edits.
- **Major refresh** (the core intent has shifted so the old URL cannot serve it, or the page cannot be salvaged): create a **new URL** and **301** the old one. This is the exception, not the default.
- **Why:** New URLs throw away accumulated signals unless the intent genuinely changed. Wrong choice wastes effort. `lib/decay.classify_refresh` routes only intent shift / big quality gap to major; otherwise in-place.

## GSC decay loop
- **Tactic:** Monitor Search Console per page. **>30% click decay over 90 days** → generate a refresh brief automatically.
- **Why:** Decay is a leading indicator you can act on; waiting for "traffic dropped" post-mortems loses months.
- **ContentFTE wiring:** Decay job emits refresh briefs; brief agent picks major vs minor route.

## dateModified bumps
- Update `dateModified` and the visible date **only after a substantive content change**. Log what changed in the refresh notes/edit log.
- **Why:** Changing dates without materially changing the content is explicitly warned against by Google's helpful-content guidance; honest dates also matter for recency signals.
- **Gate:** The engine flags a date change when there is no substantive content diff (`lib/freshness.py`, `lib/quality_gate.py`).

## SEO drift snapshots
- **Tactic:** Snapshot rankings, indexed pages, and key on-page facts to SQLite on a schedule; diff baseline vs current.
- **Why:** Catches silent regressions (lost schema, dropped pages, title rewrites) before they cost quarters.

## Recency as citation factor
- LLMs prefer fresh sources. A current page with 2026 data beats a better 2023 page for citations.
- **Rule:** Date-sensitive claims (stats, pricing, "best" lists) get a refresh SLA: review every 6–12 months.

## Honest recovery timelines
- **Site moves:** expect 1–3 months for rankings to settle (Illyes, via Search Central Live Deep Dive Barcelona recap, Oct 2026).
- **Core-update recovery:** typically 3–6 months, and only after genuine quality improvement — not tweaks.
- **Why this is in the pack:** set client expectations honestly at refresh/retainer pitch time. Promising "recovery in 2 weeks" after a core update is how agencies lose trust. The decay loop above finds problems fast; fixing them still takes calendar time.

## Core-update freeze rule (Nov 2026)
- The November 2026 core update began Nov 10 (third of 2026; Mar 27–Apr 8, May 21–Jun 2), rolling up to 2 weeks (~Nov 24). Google calls it a "regular update" with no stated systems changed.
- **Rule:** freeze refresh/decay decisions during a core-update rollout **and for at least 1 full week after completion** before judging impact. Reacting mid-rollout misreads rollout noise as signal — and the GSC Generative AI logging bug Nov 9–11 makes that window's data doubly unreliable.
- **Why:** a refresh triggered by rollout noise burns revision budget on pages that were never actually losing.

## Core-update log: December 2026 + January 2027 freshness (Dec 2026)
- The **December 2026 core update ran Dec 2–18** — announced late (Dec 16), complete Dec 18. The "not started" readings in early December were announcement lag, not absence. Annotate GSC accordingly; December comparisons carry a **holiday-week caveat** (Thanksgiving/Black Friday/Cyber Monday traffic distorts baselines).
- A **January 2027 core update is preannounced with a freshness focus**. Genuine currency wins: refresh date-sensitive pages with real updates before it lands — date bumps without substance fail the date-honesty check (see eval-gates.md).
- **Rule:** freeze rule applies to both updates — judge impact at least 1 full week after completion, against a pre-update baseline, never against a holiday week.
