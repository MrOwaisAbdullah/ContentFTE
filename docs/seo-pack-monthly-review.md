# seo-pack monthly review

Task D5 of `docs/seo-pack-alignment.md`. Keeps `skills/seo-pack/` honest. The pack states facts about Google, AI search and
markup that change; this is the routine that rechecks them. It follows `skills/seo-pack/references/update-radar.md`
(approve before merging; mark superseded, never silently delete).

**Who:** the project owner or whoever maintains the skill. **When:** the first working week of each month, and extra after any
confirmed major Google update. **Time:** about an hour.

## Rule that matters most

Only write "checked" for a page you actually opened that day. If you could not open it, write "not checked" and leave the
pack's text as it is. Search snippets and blog summaries are leads, not confirmation.

## Checklist

Open each page, read the relevant part, and note: still true / changed / could not open.

| # | Fact the pack relies on | Page to open | Pack file that depends on it |
|---|---|---|---|
| 1 | FAQ structured data status (rich results ended, markup still valid) | Google Search Central: FAQ structured data | onpage-aeo, structured-data, agent-readiness |
| 2 | Spam policies: scaled content abuse, site reputation abuse, expired domains | Google Search Central: spam policies | spam-guardrails, keyword-strategy, gray-policy |
| 3 | Guidance on AI-generated content | Google Search Central: using generative AI content | ai-content-policy |
| 4 | AI features and your website (no special optimisation; query fan-out; llms.txt and markdown not used) | Google Search Central: AI features and AI optimisation guide | geo-citability, agent-readiness |
| 5 | Helpful, people-first content and E-E-A-T | Google Search Central: creating helpful content | experience-authorship, onpage-aeo |
| 6 | Publication dates guidance | Google Search Central: publication dates | refresh-decay, eval-gates |
| 7 | Title links, meta description, snippet controls | Google Search Central: title links, snippets | meta-and-indexing, onpage-aeo |
| 8 | Structured data that still earns a result | Google Search Central: structured data gallery | structured-data |
| 9 | Core Web Vitals thresholds and how they are used | web.dev and Search Central page experience | technical-foundations |
| 10 | Generative AI performance report in Search Console | Search Console Help | refresh-decay, geo-citability |
| 11 | Image guidance (alt text, formats, large-image eligibility) | Google Search Central: image SEO | images |
| 12 | Confirmed ranking updates since last month | Google Search Status Dashboard | update-radar |
| 13 | Review of product and listicle content | Google Search Central: write high-quality reviews | geo-citability, spam-guardrails |

Also skim, as leads only: Search Engine Roundtable, Search Engine Journal, Search Engine Land, and the announcements of
Google, OpenAI and Perplexity for anything that changes citations.

## What to do with each result

- **Still true:** record "checked" with the date. No edit.
- **Changed and Google-confirmed:** propose the exact edit (file, old text, new text, source URL, date). Approve it, make
  it, and add it to the changelog. If code enforces the old rule, open a task in `docs/seo-pack-alignment.md` (section C).
- **Changed but only reported by others:** write it under "unverified, watching" in `update-radar.md`. Do not change a rule.
- **Contradicts a tactic the pack recommends:** run the gray-policy test (`gray-policy.md`, `spam-guardrails.md`) before keeping it.
- **Could not open:** write "not checked", keep the text, retry within the week.

## Record it

Add a dated entry at the top of the changelog in `skills/seo-pack/SKILL.md`:

```
### YYYY-MM-DD — monthly review
Checked (opened that day):
- <page title> <URL> -> still true | changed: <one line>
Not checked: <page> (<reason>)
Edits made: <file>: <what and why>   |   none
Watching (unverified): <one line each>
Follow-up tasks: <task or none>
```

## After any edit

1. Update the rule-to-enforcement matrix (`docs/seo-pack-enforcement-matrix.md`) if a rule's status changed.
2. If code changed, run the targeted tests (`tests/test_seo_pack_alignment.py`, `tests/test_tactics_wiring.py`, the quality gate tests), then the full suite once.
3. Run `python scripts/improvement_status.py --check` so the status docs stay in sync.

## Not automated yet

The pack describes a weekly scheduled scan (update radar). No such job exists in the engine; this monthly checklist is the
manual stand-in. Building the weekly digest is a separate task.
