# seo-pack enforcement matrix

Date: 2026-12-21. Covers all 20 files in `skills/seo-pack/references/`. For each rule: is it enforced by code, only
warned about, only an instruction to the agents, or not implemented. Task D2 of `docs/seo-pack-alignment.md`.

How this was built: for every rule the code was searched for the mechanism and the gate was read
(`lib/quality_gate.py`). A rule is marked **Enforced** only where the gate adds it to `blocking`. Where I could not tell,
it says so. No rule was exercised against real articles for this document; the test suite covers the mechanisms
(`tests/test_seo_pack_alignment.py`, `tests/test_tactics_wiring.py`, the gate and linkguard tests).

## Status key

| Status | Meaning |
|---|---|
| **Enforced** | Code refuses to approve or publish (a `blocking` reason in the quality gate, or a hard refusal in the service). A human can force it. |
| **Warned** | Code checks and shows a warning; nothing is blocked. |
| **Built** | A feature or builder exists (for example llms.txt, schema). It runs; it is not a gate. |
| **Prompt-only** | The agents are told to do it. No code checks the result. |
| **Process** | A human or scheduled routine does it. Not in the engine. |
| **Not built** | Nothing implements it. |

## What the gate does today (`lib/quality_gate.py`)

**Blocks** (a reason is added to `blocking`):
- no content; failed generation checks; near-duplicate of an existing article; missing disclosure on a listicle or comparison
  page; a programmatic page without its own data; claims not supported by the research on file; the eval gate (90+ overall,
  no sub-score under 80); broken external links (only when the link check is switched on).
- Experience and code-snippet checks block only when their mode is set to `block`; the default is a warning.

**Warns** (advisory): date change with no content change; answer-engine lint findings (TL;DR, question headings, attributed numbers,
sources, title length and keyword position); missing image alt text or recorded dimensions; unverifiable links; no original
data or voice note; overlap with another article; claims that could not be checked because no research is on file.

Separately, the publish step refuses an image with no alt text (unless forced) and enforces the per-site publishing-rate cap.

## Matrix

### agent-readiness.md

| Rule | Status | Where |
|---|---|---|
| llms.txt (optional, low priority) | Built | `lib/geo.py` `generate_llms_txt`, `sdk/service_sites.py` |
| Markdown alternates (experimental) | Built | `lib/geo.py` `markdown_alternate`, `sdk/server.py`, `sdk/service_publishing.py` |
| Image provenance tag on AI images | Built (runs on generation) | `lib/image_provenance.py` |
| WebMCP readiness | Not built | none |
| Lighthouse agentic-browsing checks | Process | none in the engine |
| Structured data (Article, Person, Organization, Breadcrumb; FAQPage only when FAQs exist) | Built | `lib/geo.py` `build_article_graph` |

### ai-content-policy.md

| Rule | Status | Where |
|---|---|---|
| A human reviews and approves before publish | Enforced | approval is gated: `sdk/service_gates.py`, `lib/quality_gate.py`; console Approvals page |
| No mass production for rankings | Enforced in part | near-duplicate block, programmatic and PAA caps (see spam-guardrails) |
| Accuracy: claims backed by sources | Enforced | `lib/factcheck.py` via the gate |

### authority-internal.md

| Rule | Status | Where |
|---|---|---|
| Internal link counts (3-8 internal, 1-3 external) | Minimums **Enforced** (blocking draft checks `internal_links`/`external_links`, `sdk/service_core.py`); caps **Warned** (gate `link_hygiene`) | `lib/linkguard.py` `check_hygiene` |
| Varied, natural anchor text (limit on exact-match reuse) | **Warned** | gate `link_hygiene`, `lib/linkguard.py` |
| Hub, guide and money-page link roles | **Warned** (when the article has a role and money pages are set) | `checks["structure"]`, `lib/linkguard.py` `check_role_links` |
| Orphan rescue (few inbound links) | Warned | `checks["structure"]` in the gate; `lib/linkguard.py` |
| Backlinks to money pages, podcasts, expert-quote platforms, micro-influencers | Process | none |

### brand-voice.md

| Rule | Status | Where |
|---|---|---|
| Brand DNA profile per site, versioned | Built | `lib/brand_dna.py` |
| Injected into every agent | Prompt-only | agent prompts in `blog_agent/` |
| Learn from sample posts | Built (distils 3-5 samples into a profile) | `lib/brand_dna.py` `distill_profile`; voice notes from `sdk/brain.py` also feed the brief in `sdk/service_generation.py` |
| Blind-distinguishability test | **Warned (proxy)** | `lib/voice_check.py`: generic-filler density, the site's banned and signature phrases; gate check `voice`. The human blind test is still a process step. |

### brief-research.md

| Rule | Status | Where |
|---|---|---|
| Discourse research (Reddit and forums) | **Warned** + prompt | brief agent step 5.15 (`blog_agent/blog_agents.py`); the engine carries `discourse` into the writer prompt (`lib/generation.py`) and the gate warns when the brief has none (`lib/serp_coverage.py` `has_discourse`) |
| SERP-gap analysis (3 missed subtopics) | **Warned** | brief agent writes them; `lib/serp_coverage.py` reads the `## SERP Gaps` lines, the writer prompt requires a section for each, and the gate warns on each gap the draft does not cover (token overlap, not meaning) |
| PAA capture and the atomisation guard | Enforced (guard), Built (builder) | `lib/tactics.py` value test and caps, `tools/tactics_tool.py` |
| Query fan-out observation | Built | `lib/sov_fanout.py`, `lib/share_of_voice.py` |

### coverage-multiplication.md

| Rule | Status | Where |
|---|---|---|
| Page + video + shorts at the same time | Process | none |
| Video script seed per article | **Built** | `lib/repurpose.py` builds it from the draft's own headings at generation and stores it in `meta["repurpose"]` (`sdk/service_generation.py`); the sheet path still uses the writer prompt (6.7) |
| Repurpose bundle (LinkedIn, X thread) | **Built** (stored), distribution **Not built** | `lib/repurpose.py`, `meta["repurpose"]`; text comes only from the TL;DR, headings and Bottom Line |
| Competitor comparison pages with disclosure | Built, disclosure Enforced | `lib/tactics.py` `build_comparison_page_spec`, `lib/disclosure.py` |
| PAA atomisation (guarded) | see brief-research | |

### eval-gates.md

| Rule | Status | Where |
|---|---|---|
| 90+ overall, no sub-score under 80, zero P0 | Enforced | `lib/eval_gate.py` via the gate |
| Citability sub-score | Enforced (as part of sub-scores) | `lib/eval_gate.py` |
| Falsifiable guidance from the critic | Prompt-only | `blog_agent/blog_agents.py`, `lib/eval_gate.py` |
| Fact-check before eval | Enforced | `lib/factcheck.py` |
| Brand files auto-loaded | Prompt-only | agent prompts |
| Revision loop (3 rounds, then a human) | Built | generation loop; escalation is the Approvals queue |
| YMYL topics need stricter review | **Enforced** | `lib/ymyl.py`: detects health/finance/legal/safety topics; blocks approval without a named reviewer (`meta.reviewed_by`), warns without a disclaimer; `YMYL_MODE=block|warn|off`. Sources-quality rule stays Prompt-only |
| Honest dates and evidence | Warned | `lib/freshness.py`, gate `freshness` |

### experience-authorship.md

| Rule | Status | Where |
|---|---|---|
| Named author only when configured, never invented | Built | `lib/geo.py` `person_node`, `identity_from_settings`; `sdk/service_generation.py` |
| First-hand experience only from real evidence | Built (prompt) and Warned | `lib/experience.py`, `lib/generation.py` prompt; gate `experience` (blocks only if mode is `block`) |
| About and editorial pages | Process | none |
| Trust signals | Process | none |

### geo-citability.md

| Rule | Status | Where |
|---|---|---|
| Citability scoring | Enforced via sub-scores | `lib/eval_gate.py` |
| Quotable stat blocks | Prompt-only | writer prompt |
| "Best X for Y" lists: neutral, linked, disclosed | Disclosure Enforced; the rest Prompt-only | `lib/disclosure.py` |
| Win-announcement posts, press releases | Prompt-only / Process | `lib/brief_templates.py` |
| Query fan-out pages | Built | see brief-research |
| Search Console and AI share-of-voice measurement | Built | `lib/search_console.py`, `lib/share_of_voice.py`, `scripts/share_of_voice_job.py` |

### gray-policy.md

| Rule | Status | Where |
|---|---|---|
| Explicit do and do-not list, hard lines | Prompt-only / Process | policy document; its mechanisms are enforced elsewhere (near-duplicate, caps, disclosure) |

### images.md

| Rule | Status | Where |
|---|---|---|
| Alt text | Enforced at publish (refuses missing alt unless forced); Warned in the gate | `sdk/service_publishing.py`, `sdk/service_media.py`, gate `images` |
| Dimensions recorded to avoid layout shift | Warned | `lib/image_format.py`, `sdk/service_media.py`; WordPress `<img>` tags are intentionally left without width/height |
| Discovery and social sizes | Built | `lib/image_look.py` (sizes), `lib/custom_site.py` (og dimensions) |
| Provenance | Built | `lib/image_provenance.py` |

### keyword-strategy.md

| Rule | Status | Where |
|---|---|---|
| Compact keyword pages, intent templates | Built | `lib/tactics.py` `classify_keyword`, `lib/brief_templates.py` |
| Cannibalisation check | Enforced (near-duplicate); Warned (overlap) | `lib/similarity.py`, `lib/ledger.py`, gate `near_duplicate` |
| Semantic clustering | Built | `lib/tactics.py` `plan_cluster` |
| Programmatic pages need unique data, with a rate cap | Enforced | `lib/programmatic.py`, gate `programmatic`, `sdk/service_publishing.py` |
| Keyword ledger and statuses | Built | `lib/ledger.py` |

### local-seo.md

| Rule | Status | Where |
|---|---|---|
| Website and profile details match | Built | `lib/gbp.py` |
| Reviews on site, fake-review monitoring, local SERP checks | Process | none |

### meta-and-indexing.md

| Rule | Status | Where |
|---|---|---|
| Title length and keyword position | Warned | `lib/aeo_lint.py` (`title_length`, `title_keyword_position`) |
| Meta description | Built | `lib/generation.py`, publish adapters |
| Canonical URLs | Built | `lib/custom_site.py`, `lib/wordpress.py`, `lib/sanity_adapter.py` |
| Robots and snippet controls, pagination | Not verified | no dedicated code found |
| Hreflang (multilingual only) | Not built | none; not needed until a site is multilingual |
| XML sitemaps | Built | `lib/geo.py`, `sdk/service_sites.py` |

### onpage-aeo.md

| Rule | Status | Where |
|---|---|---|
| TL;DR 40-60 words | Warned | `lib/aeo_lint.py` |
| Question-form H2s | Warned | `lib/aeo_lint.py` |
| FAQ block, FAQPage schema optional | Built (minimum per brief or `FAQ_MIN`); schema only when FAQs exist | `lib/brief_templates.py`, `lib/generation.py`, `lib/geo.py` |
| First sentence answers intent, definition sentences | Prompt-only | writer prompt |
| Length matches intent | Prompt-only | brief template |
| Title and H1 rules | Warned | see meta-and-indexing |

### refresh-decay.md

| Rule | Status | Where |
|---|---|---|
| Decay detection (over 30% click loss in 90 days) | Built | `lib/decay.py`, `scripts/decay_job.py` |
| In-place refresh is the default; new URL plus 301 only for a structural change | Built | `lib/decay.py` (`REFRESH_POLICY`) |
| dateModified only after a real change | Warned | `lib/freshness.py`, gate `freshness` |
| SEO drift snapshots | Built | `lib/serp_drift.py` |
| Recency review SLA | Process | none |
| Search Console as the measurement of record | Built | `lib/search_console.py` |

### spam-guardrails.md

| Rule | Status | Where |
|---|---|---|
| Programmatic and PAA volume caps, value test | Enforced | `lib/programmatic.py`, `lib/tactics.py`, `sdk/service_publishing.py` |
| Disclosure on listicles and comparisons | Enforced | `lib/disclosure.py` |
| Near-duplicate block | Enforced | `lib/similarity.py` |
| Site-reputation abuse, expired domains, link schemes | Process | policy only |

### structured-data.md

| Rule | Status | Where |
|---|---|---|
| Use Article, Person, Organization, Breadcrumb; FAQPage optional; do not rely on deprecated types | Built | `lib/geo.py` |
| Validate markup | Process | none (no automated validation) |

### technical-foundations.md

| Rule | Status | Where |
|---|---|---|
| Crawlability, indexation, structure audit | Process | none |
| Core Web Vitals | **Built** | `lib/pagespeed.py` reads PageSpeed Insights field data (lab fallback); `scripts/update_radar.py` checks each site's home page weekly and reports metrics that are not good. Not per article, not in the gate |
| XML sitemaps | Built | see meta-and-indexing |
| IndexNow and Bing submission (not Google) | Built | `lib/indexing.py` |
| Search Console, GA4, PageSpeed, CrUX | Search Console and GA4: Built (`lib/search_console.py`); PageSpeed: Built (`lib/pagespeed.py`); CrUX history: Not built | |
| Slug collisions and duplicates | Built | `lib/geo.py` `next_available_slug`, `lib/similarity.py` |

### update-radar.md

| Rule | Status | Where |
|---|---|---|
| Weekly scheduled scan of the watch list | **Built** | `lib/update_radar.py` (10 Google/feed sources, fingerprints in `seo_cache`), run weekly by `lib/jobs_loop.py` / `scripts/run_jobs.py` through `scripts/update_radar.py`; digest to Discord when `DISCORD_WEBHOOK_URL` is set. It reports that a source changed, it does not judge what the change means |
| Digest, approve, record in the changelog | Process | `skills/seo-pack/SKILL.md` changelog |

## Gaps this matrix exposed

Closed on 2026-12-21 (tests in `tests/test_seo_pack_gaps.py`):

1. **YMYL topics**: detected and gated (`lib/ymyl.py`). Blocks approval without a named reviewer.
2. **Blind-distinguishability**: a proxy runs on every draft (`lib/voice_check.py`, warning). It measures generic filler and
   the site's own phrases. It cannot replace a person picking the client's draft out of three, which stays a manual step.
3. **SERP-gap coverage**: the writer prompt requires a section for each gap and the gate warns on any the draft misses.
4. **Discourse research**: carried into the writer prompt; the gate warns when the brief has none.
5. **Weekly update radar**: scheduled (`lib/update_radar.py`).
6. **Core Web Vitals**: measured weekly per site home page (`lib/pagespeed.py`).

Also closed on 2026-12-21:

7. **Video seed and repurpose bundle**: built from the draft and stored on the article. Distribution to LinkedIn or X is still
   not built.
8. **Link rules**: severity confirmed. Minimum link counts block (draft checks); caps, anchor repetition and role rules warn.
   The external-link liveness check stays off unless `QUALITY_GATE_CHECK_LINKS=1`.

Still weak, by design:

- The SERP-gap and voice checks are word-level heuristics; YMYL detection is a keyword list (it can miss unusual phrasing
  or flag a harmless page, which `force` overrides and is audited).
