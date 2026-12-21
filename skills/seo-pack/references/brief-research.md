# Brief Research

## Discourse research (API-free)
- **Tactic:** Mine what people are *actually saying* about the topic in the last 30 days — Reddit threads, forums, niche communities, social posts. Compile real questions, complaints, and phrasing into a brief appendix.
- **Why:** This is where PAA questions, fan-out queries, and authentic audience language come from. SERP tools show what ranks; discourse shows what people want.
- **Rule:** Append the top 10–15 verbatim questions/phrases to every brief. Use their wording in H2s where natural.
- **ContentFTE wiring:** Prompt-level research guidance; the agent performs this before SERP analysis.

## SERP-gap analysis
- **Tactic:** Pull top-3 ranking pages' headings. Identify 3 subtopics they all miss — that's the unique angle.
- **Why:** "Better than #1" loses; "covers what #1–3 miss" wins.
- **Rule:** Brief must name the 3 missed subtopics explicitly. Draft must cover all 3.
- **ContentFTE wiring:** Brief agent emits the gap list; eval checks coverage.

## PAA capture + atomisation guard
- **Tactic:** Harvest People Also Ask questions for the target query and its variants.
- **Why:** PAAs are Google's own list of sub-intents worth satisfying.
- **Default rule:** Answer most PAAs on the parent page (2–4 sentences each) or as FAQ entries.
- **Atomisation guard (before creating a separate page per question):** A PAA question may become its own page only if it passes a **value test**:
  1. It has its own **unique data, concrete example, or distinct angle** (a real answer of its own — not a rewritten parent paragraph);
  2. Intent is genuinely distinct from the parent (not just a wording variation);
  3. It is worth a standalone result.
  Otherwise **merge/answer it on the parent page** (or leave it in the FAQ); do not create a thin page.
- **Caps:** Respect the per-site weekly cap (`PAA_WEEKLY_MAX`) and per-cluster cap (`PAA_CLUSTER_MAX`); default is to stop or merge once caps are reached. The engine tracks page specs in `AuditLog` and can return "merge into parent" guidance without creating a page.
- **No FAQPage requirement:** The atomised page spec does **not** require FAQPage JSON-LD, and missing FAQ schema is never a blocker. FAQ rich results ended in May 2026. Emit FAQPage only optionally.
- **Scaled-content warning:** One-question pages at ~120 words multiplied across many questions are the scaled-content-abuse pattern when they add little value. Do not mass-produce them; cap and justify each.
- **ContentFTE wiring:** Brief includes PAA list with an atomize-vs-answer decision per question. Builder: `lib/tactics.build_paa_page_spec`.

## Query fan-out observation
- **Tactic:** Note which sub-queries LLMs in this niche actually fan out into (test with ChatGPT/Perplexity on the topic; watch Search Console/Bing data where available).
- **Why:** Users' questions are often broader than the typed query; Google documents query fan-out for AI features.
- **Rule:** Brief lists 5–10 observed fan-out queries; each becomes a section or candidate page only where intent is distinct and the value test passes.
- **ContentFTE wiring:** Fan-out list feeds the cluster plan (`keyword-strategy.md`).
