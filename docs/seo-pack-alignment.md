# seo-pack alignment audit and tasks

Date: 2026-12-21. Scope: `skills/seo-pack/` (SKILL.md and 13 reference files), and how far the engine enforces what it says.
Status: implemented in the working tree on 2026-12-21 (see the Status section below); not committed.

## Status (2026-12-21)

| Group | State | Notes |
|---|---|---|
| A. Skill text | Done | All F-findings corrected in `skills/seo-pack/`; one tracked copy (`.claude/skills/seo-pack` is a junction); dated changelog in `SKILL.md` |
| B. New references | Done | 7 new files (ai-content-policy, experience-authorship, images, meta-and-indexing, spam-guardrails, structured-data, update-radar); the pack now has 20 references; YMYL and Search Console sections added; `SKILL.md` table updated |
| C1 FAQ optional | Done | `lib/geo.py`, gate, brief templates |
| C2 PAA guard | Done | `lib/tactics.py`, `tools/tactics_tool.py` |
| C3 programmatic data + rate cap | Done | `lib/programmatic.py`; gate blocks; publish enforces the cap |
| C4 date change without diff | Done (warning) | `lib/freshness.py` |
| C5 disclosure | Done (blocking) | `lib/disclosure.py` |
| C6 title warnings | Done (warning) | `lib/aeo_lint.py` |
| C7 author and evidence | Done | `lib/experience.py`, `lib/generation.py`, `sdk/service_generation.py`; no invented author |
| C8 alt text and dimensions | Done | `lib/image_format.py`, media and publish services, custom-site OG, Sanity adapter; WordPress `<img>` tags intentionally unchanged |
| C9 refresh default | Done | `lib/decay.py` wording and actions |
| D1 verify against Google | Done 2026-12-21 | sources recorded in the `SKILL.md` changelog |
| D2 enforcement matrix | Done | `docs/seo-pack-enforcement-matrix.md` (20 references) |
| D3 tests | Done | `tests/test_seo_pack_alignment.py` (17) and `tests/test_seo_pack_gaps.py` (11); full suite green |
| D4 status docs | Done | `docs/improvement-status.json` notes; `scripts/improvement_status.py --check` passes |
| E. Matrix gaps 1 to 8 | Done 2026-12-21 | YMYL gate, SERP-gap coverage, voice proxy, discourse on the brief, weekly update radar, Core Web Vitals check; see the matrix |
| D5 monthly review | Done | `docs/seo-pack-monthly-review.md` |

All eight matrix gaps are closed (the last two: video seed and repurpose bundle stored per article, link-rule severity confirmed and the caps warned). Not built: posting the bundle to LinkedIn or X.

Nothing in this work is committed or pushed.

## How this was checked

1. Read every file in the skill.
2. Searched the code (`lib/`, `tools/`, `blog_agent/`, `sdk/`) to see which rules the engine actually enforces.
3. Checked the claims that are most likely to have changed against current public sources (links at the end). The search tool
   returned mostly secondary reporting, not Google's own pages, so **each "changed" finding below must be confirmed against
   Google's page before the skill is edited** (task D1).

Nothing was verified by running the pipeline on real articles.

## Summary

The skill is a solid, well-organised checklist and the engine already enforces much of it. What needs attention:

- **3 claims that are now wrong or overstated** (FAQ rich results, llms.txt, "GEO needs special optimisation").
- **3 practices that carry spam-policy risk** at scale (one-question pages of about 120 words, programmatic pages, self-ranked "best X" lists).
- **3 rules that contradict each other or the code** (internal anchor text, "always bump dateModified", refresh via new URL).
- **Several unsourced numbers** presented as facts.
- **Gaps**: nothing on experience and authorship (E-E-A-T), AI-content review, images, meta description and snippet controls, YMYL topics, or which structured data still earns anything.
- **Two copies of the skill** that have drifted apart.

## What the engine already enforces (confirmed by finding the code, not by testing it)

| Skill rule | Where in code |
|---|---|
| 90+ gate, any sub-score below 80 blocks, citability sub-score | `lib/eval_gate.py`, `lib/quality_gate.py` |
| TL;DR 40-60 words, question-style H2s, attributed numbers, 3+ source domains (warnings) | `lib/aeo_lint.py` |
| 3-8 internal and 1-3 external links, anchor reuse limit, orphan check | `lib/linkguard.py` |
| Fact-check before eval | `lib/factcheck.py` |
| Cannibalisation and duplicate checks | `lib/ledger.py`, `lib/similarity.py` |
| Click-decay refresh (more than 30% over 90 days), major vs minor | `lib/decay.py` (falls back to the non-destructive policy) |
| Article, Person, Organization, BreadcrumbList, FAQPage graph; sameAs; dateModified | `lib/geo.py` |
| llms.txt and markdown alternates | `lib/geo.py` |
| IndexNow and Bing submission | `lib/indexing.py` |
| AI image provenance tag | `lib/image_provenance.py` |
| Brand voice profile | `lib/brand_dna.py` |
| PAA and comparison page builders | `lib/tactics.py` |

Not found in the code (or not checked): a blind-distinguishability test for voice, the "discourse research" step, the video script
seed, the repurpose bundle, and an explicit unique-value check for atomised pages. See task D2.

## Findings

Priority: **P1** fix soon (wrong or risky), **P2** correct when editing, **P3** nice to have.

### Wrong or overstated

| # | Pri | Where | Problem | What to do |
|---|---|---|---|---|
| F1 | P1 | onpage-aeo, agent-readiness, eval-gates | Says to ship FAQPage JSON-LD on every post and counts "missing schema" as a P0 blocker. Reports say Google ended FAQ rich results for all sites in May 2026. The markup is still valid and Google still reads it to understand the page, but it no longer earns a visible result. | Keep the FAQ block (readers, answer extraction). Make FAQPage markup optional and never a blocker. Stop measuring FAQ rich results. Remove any FAQ rich-result check from QA. |
| F2 | P1 | agent-readiness | Calls llms.txt "the emerging standard LLMs check". Google says it does not use it for AI Overviews or AI Mode, and a study of 137K sites found most files never requested. Lighthouse's agentic checks do look for it. | Reword as optional and low priority: no search benefit expected, cheap to publish, useful for agent tooling. Do not sell it as a visibility feature. Mark markdown alternates "experimental" ("nobody does it yet" is not verified). |
| F3 | P1 | geo-citability, eval-gates | Citability scoring is described as "aligned with Google's AI Optimization Guide". Google's own guide says AI Overviews and AI Mode use the same index and ranking systems and need no special optimisation. | Keep citability as a writing-quality heuristic, drop the claim that Google requires it. Keep query fan-out (Google documents it). Add the Search Console AI-features report as the measurement source (confirm it exists, task D1). |

### Spam-policy risk at scale

| # | Pri | Where | Problem | What to do |
|---|---|---|---|---|
| F4 | P1 | brief-research, coverage-multiplication, `lib/tactics.py` (`PAA_ANSWER_TARGET_WORDS = 120`) | One question per page at about 120 words, under a `/keyword-faq/` folder, multiplied across many questions, is the pattern the scaled-content-abuse policy describes (many pages, little value each). | Add a value test before a PAA page is created: needs its own unique data, example or angle; otherwise answer it on the parent page. Cap how many such pages a site gets per week and per cluster. Consider noindex or merge for ones that stay thin. |
| F5 | P1 | keyword-strategy (programmatic) | The "unique data per page" rule is stated but not enforced at eval. | Enforce it: a programmatic page without its own data fails the gate. Add a publishing-rate cap per site. |
| F6 | P2 | geo-citability | "Best X for Y" lists where the client ranks first, plus win announcements and press releases, rely on neutrality and disclosure. | Make disclosure of the client relationship a required element (the comparison spec already does this). Check Google's current stance on self-promotional lists before leaning on this tactic (D1). |
| F7 | P2 | gray-policy | The policy is to never name gray tactics and implement "the mechanism quietly". That is a posture, not a safeguard, and "high-authority platforms" content can overlap with the site-reputation-abuse policy if it is rented space rather than your own content. | Rewrite as an explicit, plain "we do / we do not" list that names the risky tactics so the agents and the team can recognise them. Keep the hard lines. State that content must be first-party and genuinely useful. |

### Contradictions and doubtful rules

| # | Pri | Where | Problem | What to do |
|---|---|---|---|---|
| F8 | P2 | authority-internal | "Use the same money-keyword phrasing in internal anchors site-wide" conflicts with the code, which limits exact-match anchor reuse. | Say: descriptive, varied, natural anchors; repeated exact-match anchors are a risk. Match what `lib/linkguard.py` enforces. |
| F9 | P2 | refresh-decay | "Always update dateModified (and the visible date) on refresh." Changing dates without a substantive change is the practice Google's date guidance warns against. | Bump only after a real content change. Log what changed. Add a check so a date change without a diff is flagged. |
| F10 | P2 | refresh-decay | A major refresh is described as "new URL plus 301". As a default this throws away the old URL's history. The engine already defaults to the non-destructive policy. | Make in-place update the default; a new URL only when the intent changed so far the old URL cannot serve it. Align the doc with `lib/decay.py`. |
| F11 | P2 | onpage-aeo | "Keyword at the start of the title, 60 characters" is stated as a rule. Google often rewrites titles and width is measured in pixels, not characters. | Treat as a guideline, not a hard fail. Check that `lib/generation.py` does not block on it. |
| F12 | P3 | local-seo | "A Google Business Profile edit should trigger a full-site recrawl request" has no source. | Remove or mark as unverified. Keep the real point: the website and profile details must match. |
| F13 | P3 | technical-foundations | IndexNow and Bing submission are listed without saying that Google does not use IndexNow. | State who benefits (Bing and other participating engines). For Google rely on sitemaps, internal links and Search Console. |
| F14 | P3 | technical-foundations | Core Web Vitals line is fine (INP replaced FID in March 2024; good = LCP 2.5 s, INP 200 ms, CLS 0.1). | Add the 75th-percentile pass rule, prefer field data (CrUX) over lab, and say it is a light signal next to intent and content. |

### Unsourced numbers presented as facts

| # | Pri | Claim | What to do |
|---|---|---|---|
| F15 | P2 | "TL;DR block lifts conversion about 33%" (onpage-aeo) | Remove or mark anecdotal. The TL;DR itself stays (it helps readers). |
| F16 | P2 | "tested average about 415 words" for compact keyword pages (keyword-strategy) | Mark anecdotal. Word count is not a ranking factor; intent match is. |
| F17 | P2 | "Refreshes routinely double traffic" (refresh-decay) | Mark anecdotal. |

Per the skill's own maintenance rule, mark these superseded with the reason, do not delete silently.

### Gaps (standard practice the skill does not cover)

| # | Pri | Topic | Suggested new file |
|---|---|---|---|
| G1 | P1 | First-hand experience, named real authors, about and editorial pages. The code has `lib/experience.py` and a Person node but the skill gives the agents no guidance. | `references/experience-authorship.md` |
| G2 | P1 | AI-generated content: allowed when helpful, but needs human review, accuracy checks, and never mass production for rankings. The console Approvals step is the control; the skill should say so. | `references/ai-content-policy.md` |
| G3 | P2 | Images: alt text, descriptive file names, modern formats, width and height to avoid layout shift, a large image (1200 px or wider) for Discover and social. Links to the featured-image sizes already built. | `references/images.md` |
| G4 | P2 | Meta description, canonical, robots and snippet controls, pagination, hreflang only when multilingual. | `references/meta-and-indexing.md` |
| G5 | P2 | Which structured data still produces a result in 2026 (Article, Breadcrumb, Organization, Product, Review where eligible), and what is deprecated (HowTo, FAQ display). | `references/structured-data.md` |
| G6 | P2 | Spam-policy checklist as a gate: scaled content, site reputation abuse, expired domains, link schemes, with the rate caps from F4 and F5. | `references/spam-guardrails.md` |
| G7 | P3 | YMYL topics (health, money, legal): stricter sources, named expert review, no unreviewed publish. | section in `eval-gates.md` |
| G8 | P3 | Search Console as the measurement of record, including the AI-features report and query mining. | section in `refresh-decay.md` |

### Housekeeping

| # | Pri | Problem | What to do |
|---|---|---|---|
| H1 | P2 | `.claude/skills/seo-pack/SKILL.md` differs from `skills/seo-pack/SKILL.md`, and the `.claude` copy is not tracked by git. | Pick one source of truth (`skills/seo-pack/`), make the other a link or delete it. |
| H2 | P3 | SKILL.md says "recheck both creators' material monthly" but the sources were removed in an earlier commit. | Reword to a monthly review against Google's pages, with a dated changelog in the skill. |

## Tasks

### A. Correct the skill text (no code)
- A1. F1 FAQ markup optional, never a blocker (onpage-aeo, agent-readiness, eval-gates).
- A2. F2 llms.txt and markdown alternates reworded as optional and experimental.
- A3. F3 citability described as a writing heuristic, fan-out kept, drop the "Google requires" claim.
- A4. F6, F7 rewrite the listicle disclosure rule and the gray-policy file as an explicit do and do-not list.
- A5. F8 to F14 the contradiction and nuance fixes above.
- A6. F15 to F17 mark unsourced numbers anecdotal and superseded, with reasons.
- A7. H1, H2 one copy of the skill, new maintenance wording, add a dated changelog.

### B. Add the missing references
- B1. G1 experience-authorship.md
- B2. G2 ai-content-policy.md
- B3. G3 images.md
- B4. G4 meta-and-indexing.md
- B5. G5 structured-data.md
- B6. G6 spam-guardrails.md
- B7. G7, G8 YMYL section and Search Console section.
- B8. Update the SKILL.md "when to use what" table for the new files.

### C. Align the engine
- C1. FAQPage markup optional: check `lib/geo.py`, `lib/quality_gate.py` and the brief templates so a missing FAQ schema is never a blocker and no check calls the FAQ rich-result API.
- C2. PAA atomisation guard in `lib/tactics.py`: value test, weekly and per-cluster cap, option to merge instead of publish. Tests.
- C3. Programmatic pages: enforce "unique data per page" at eval and add a per-site publishing-rate cap. Tests.
- C4. dateModified rule: flag a date change with no content diff; bump only on substantive change. Tests.
- C5. Listicle and comparison disclosure required by the gate (build on the existing comparison spec).
- C6. Title length and keyword position are warnings, not blockers (confirm in `lib/generation.py`).
- C7. Experience and author: make the Person node and a first-hand-experience prompt part of the draft brief where the site has an author configured; never invent an author (the code already refuses to).
- C8. Alt text and image dimensions in the publish step (check `lib/wordpress.py`, `lib/sanity_adapter.py`, `lib/markdown_parser.py`).
- C9. Refresh policy default: confirm in-place is the default everywhere (`lib/decay.py`), and the doc matches.

### D. Verify and keep current
- D1. Confirm every F1 to F6 and F9 finding against Google's own pages (FAQ structured data page, spam policies, AI features guide, date guidance, Search Console help) and the AI-features report, before editing the skill. Record the date and URL in the skill changelog.
- D2. Build a rule-to-enforcement matrix covering all 13 references, marking each rule as enforced, warned, or prompt-only, including the items not found in the code (voice blind test, discourse research, video seed, repurpose bundle).
- D3. Test pass: run the targeted suites (`tests/test_tactics_wiring.py`, `tests/test_brief_floor.py`, the eval and linkguard tests) after each code change; full suite once at the end.
- D4. Keep `docs/improvement-status.md` in sync (`scripts/improvement_status.py --check`).
- D5. Monthly review against Google's pages; the changelog records what was rechecked.

### Suggested order
1. D1 (confirm findings), then A (text fixes) and H1. This is cheap and removes the wrong claims.
2. C1, C2, C3, C5 (the spam-risk and FAQ items). These change what the engine publishes.
3. B (new references), C4, C6 to C9.
4. D2 to D5 alongside.

## Sources used for the "changed" findings

These are search results, mostly secondary; confirm against Google's pages (D1).

- FAQ rich results: [Google FAQ structured data page](https://developers.google.com/search/docs/appearance/structured-data/faqpage),
  [Search Engine Journal](https://www.searchenginejournal.com/google-drops-faq-rich-results-from-search/574429/),
  [Search Engine Roundtable](https://www.seroundtable.com/google-drops-faq-rich-results-41298.html)
- Scaled content abuse: [Google spam policies update](https://developers.google.com/search/blog/2024/03/core-update-spam-policies),
  [Google guidance on generative AI content](https://developers.google.com/search/docs/fundamentals/using-gen-ai-content)
- llms.txt: [Search Engine Journal on Mueller's view](https://www.searchenginejournal.com/googles-mueller-says-llms-txt-cant-help-llms-differentiate-sites/545041/),
  [Ahrefs study of 137K sites](https://www.ahrefs.com/blog/llmstxt-study/),
  [Search Engine Land](https://searchengineland.com/google-says-normal-seo-works-for-ranking-in-ai-overviews-and-llms-txt-wont-be-used-459422)
- AI features guidance: [Google, AI features and your website](https://developers.google.com/search/docs/appearance/ai-features)
- Core Web Vitals: [web.dev thresholds](https://web.dev/articles/defining-core-web-vitals-thresholds)
