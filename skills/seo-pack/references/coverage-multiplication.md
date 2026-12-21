# Coverage Multiplication

One keyword's research should produce more than one useful asset — without turning into thin scaled content.

## Page + video + shorts/social (simultaneous)
- For priority keywords, plan the web page, a YouTube video, and short-form variants **at the same time**.
- **Why:** Simultaneous publication can reinforce discovery across surfaces; staggered releases lose momentum. Measure rather than assume compounding.

## Video script seed per article
- Every brief includes: suggested video title + 3 talking points.
- **Why:** Web-first, but the seed makes future video production a fill-in exercise, not new research.

## Repurpose bundle
- Every article gets a draft bundle: LinkedIn post, X thread, short-video script.
- **Why:** Distribution assets can be produced while the research is fresh. Store now, distribute later.

## Competitor brand-name targeting
- Create honest comparison content targeting competitor brand names ("[Client] vs [Competitor]").
- **Rule:** Fact-checked, neutral tone, and **disclose the client relationship**. The prospect searching the competitor's name should get a genuinely useful comparison.
- **Comparison-page spec:** H1 `[Client] vs [Competitor]` (client first is fine for the comparison title); TL;DR naming who each option suits; a 4–6 criterion selection table; per-option strengths/weaknesses/best-for; a head-to-head Markdown pipe table; FAQ block; Sources box. State the competitor's real strengths (no strawman), **link out to the competitor's own site**, disclose the relationship, mark unknown values "not published", and run the fact-check gate before publish. Builder: `lib/tactics.build_comparison_page_spec`.
- **Gate:** Listicle/comparison content must carry disclosure; the quality/eval gate flags missing disclosure for list-style or comparison articles.

## PAA atomization (guarded)
- High-value PAA questions may get dedicated pages **only when they pass the value test** (own unique data/example/angle, distinct intent) and stay within weekly and per-cluster caps. Otherwise answer on the parent page or merge into it.
- **Why:** One question can be its own ranking asset when it has enough substance; otherwise it is thin content and a spam-policy risk.
- **Rule:** The on-page FAQ block stays for UX. `FAQPage` schema is optional, not required, and never a blocker. Do not mass-produce ~120-word pages per question; see `brief-research.md` and `spam-guardrails.md`.
- **ContentFTE wiring:** `lib/tactics.py` value test + caps; `tools/tactics_tool.py` exposes opt-in atomisation and merge guidance.
