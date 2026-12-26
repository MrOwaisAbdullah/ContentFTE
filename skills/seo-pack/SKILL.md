---
name: seo-pack
description: SEO/AEO/GEO tactic library for content agents — keyword strategy, brief research, on-page, citability, authority, refresh, agent-readiness, eval gates, brand voice, local, coverage multiplication, gray-policy, technical foundations, experience, AI-content policy, images, indexing, structured data, spam guardrails.
---

# SEO Skill Pack

Tactics library for ContentFTE's brief, draft, and eval agents — and for any human or Claude Code user writing or auditing SEO content. The tricks live here so they don't have to be hardcoded into prompts.

## When to use what

| Reference | Use when… |
|---|---|
| `references/keyword-strategy.md` | Picking keywords, brief outlines, planning clusters/programmatic pages, avoiding cannibalization |
| `references/brief-research.md` | Building a brief: gathering real questions, SERP gaps, discourse, fan-out queries |
| `references/onpage-aeo.md` | Drafting or reviewing an article's on-page structure (titles, TL;DR, H2s, FAQs) |
| `references/geo-citability.md` | Optimizing for AI Overviews / ChatGPT / Perplexity citations |
| `references/authority-internal.md` | Internal linking, topical authority planning, backlink strategy |
| `references/refresh-decay.md` | Refreshing old content, detecting traffic decay |
| `references/agent-readiness.md` | Making a site/page consumable by crawlers, LLMs, and agents |
| `references/eval-gates.md` | Evaluating a draft — scores, gates, fact-check ordering |
| `references/brand-voice.md` | Defining or applying a brand's voice |
| `references/experience-authorship.md` | Author bylines, Person markup, first-hand experience, about/editorial pages |
| `references/ai-content-policy.md` | Using AI to draft: review, accuracy checks, disclosure, and scaled-content limits |
| `references/images.md` | Alt text, file names, formats, image dimensions, discovery/social image sizes |
| `references/meta-and-indexing.md` | Meta descriptions/titles, canonical, robots and snippet controls, pagination, hreflang |
| `references/structured-data.md` | Which schema still earns a result in 2026 and how to emit JSON-LD honestly |
| `references/spam-guardrails.md` | Pre-publish spam-policy checklist and rate caps (scaled content, reputation abuse, links) |
| `references/local-seo.md` | Local business sites (GBP, reviews, entity consistency) |
| `references/coverage-multiplication.md` | Turning one keyword into a page + video + social bundle |
| `references/gray-policy.md` | Before using any tactic that smells gray-hat — read first |
| `references/technical-foundations.md` | Site audits, pre-content health checks, publishing mechanics |
| `references/update-radar.md` | Keeping the pack current: what to watch, what qualifies, the biweekly digest process |
| `references/content-rules.md` | Operator policy — topic selection (LASTING/NEWS 2:1), publish-blocking quality gate, post-publish review, monthly report. Overrides looser guidance elsewhere in the pack |

## Sources

Distilled from practitioner SEO/AEO/GEO systems and open-source SEO skill implementations, plus general SEO practice where background knowledge was assumed (technical foundations, on-page basics).

## Maintenance

Recheck both creators' material **monthly**. Append new tactics with source + date. **Never silently remove a tactic** — mark it superseded and explain why.

The pack stays current through the **update radar** (`references/update-radar.md`): a weekly scheduled digest watches Google updates, AI search changes, and spec changes, and proposes pack edits for operator approval. Nothing merges without approval.

## Changelog

### 2026-12-26 — December 2026 notes added, corrections kept
- A newer copy of the pack added December 2026 notes (Search Console query mining, best-of lists, AI referral tracking,
  technical minimum, outreach). Those notes are not verified against their sources.
- The same copy had older text in places. Restored: optional FAQ markup, the value test and caps for one-question pages,
  IndexNow not used by Google, the do / do-not list, varied anchors, in-place refresh and honest dates, the YMYL rules,
  anecdotal figures marked as such, and the six topic files in the table above.

### 2026-12-22 — radar notes merged, unverified
- Appended October to December 2026 radar notes (AI crawlers, llms.txt, AI search surfaces and measurement, core
  updates, technical checks) to the reference files. Notes that reversed an earlier correction (FAQPage on every post,
  one page per question, repeated money-keyword anchors, profile edits triggering recrawls) were left out.

### 2026-12-22 — operator content rules
- Added `references/content-rules.md` (topic mix, publishing gate, after-publishing review, monthly report) from the
  operator, and enforced it in the engine. It overrides looser guidance, including FAQ-style auto-publishing: a person
  approves every post while the rules block.

### 2026-12-21 — enforcement of the remaining matrix gaps
- YMYL topics are now detected and gated in code (`lib/ymyl.py`); the voice distinctiveness proxy, SERP-gap coverage,
  discourse-on-brief check, weekly update radar (`lib/update_radar.py`) and Core Web Vitals check (`lib/pagespeed.py`)
  were built. See `docs/seo-pack-enforcement-matrix.md`.

### 2026-12-21 — alignment audit corrections and expansion
- Rewrote FAQ guidance: FAQPage JSON-LD is optional, never a blocker, and no
  longer earns a rich result (F1). Checked against
  `https://developers.google.com/search/docs/appearance/structured-data/faqpage`
  (FAQ rich results ended May 2026; FAQ search appearance and Reports API
  support removed June 2026; Search Console API support removed Aug 2026).
  FAQPage markup remains valid for understanding the page.
- Reworded llms.txt as optional/low priority and markdown alternates as
  experimental (F2). Checked against
  `https://developers.google.com/search/docs/fundamentals/ai-optimization-guide`
  (Google ignores LLMS.txt/AI text/Markdown files and requires no special
  markup. Query fan-out documented; separate pages per query variation for
  rankings violate scaled-content abuse).
- Replaced citability "Aligned with Google's AI Optimization Guide" with a
  writing-quality heuristic (F3). Checked against
  `https://developers.google.com/search/docs/appearance/ai-features` and the
  AI optimization guide above (same index and ranking systems; no additional
  requirements for AI Overviews/AI Mode).
- Added PAA atomisation guard: value test, weekly and per-cluster caps, merge
  option (F4). Checked against the scaled-content-abuse policy at
  `https://developers.google.com/search/docs/essentials/spam-policies`.
- Required disclosure and first-hand evidence for "Best X for Y" lists (F6).
  Checked against `https://developers.google.com/search/docs/specialty/ecommerce/write-high-quality-reviews`
  and the spam policies page.
- Rewrote `gray-policy.md` as an explicit do/do-not list, aligned internal
  anchor guidance with `lib/linkguard.py` (F8), removed the unverified GBP
  recrawl claim (F12), clarified IndexNow/Bing vs Google and Core Web Vitals
  nuance (F13/F14), and made in-place refresh with substantive-only
  `dateModified` bumps the default (F9/F10). Checked date guidance at
  `https://developers.google.com/search/docs/fundamentals/creating-helpful-content`
  and `https://developers.google.com/search/docs/appearance/publication-dates`.
- Marked unsourced numbers anecdotal/superseded: TL;DR ~+33% conversion
  (F15), compact ~415-word average (F16), "refreshes double traffic" (F17).
- Added references for experience/authorship, AI content policy, images,
  meta/indexing, structured data, spam guardrails, and `update-radar.md`;
  added YMYL section to `eval-gates.md` and Search Console measurement section
  (including the Generative AI performance report, checked at
  `https://support.google.com/webmasters/answer/16984139`) to
  `refresh-decay.md`.
- Title length/keyword position rules downgraded to warnings/guidelines (F11).
