# On-Page SEO + AEO

## Title & H1
- Aim to put the keyword near the **start** of the title tag and H1 — as a guideline, not a hard rule. Title length is best judged in rendered pixels (roughly 50–60 characters is a safe starting point); Google often rewrites titles, and H1 should match the user's intent (not be clever for its own sake).
- **Why:** Front-loading often helps click-through and relevance, but it is not a gate. The engine's title/keyword-position checks are **warnings** only, never blockers.
- **ContentFTE wiring:** `lib/aeo_lint.py` / quality-gate warnings report long titles or a keyword that is not near the start; they do not block approval.

## First sentence answers intent
- Open the article body with the direct answer — no throat-clearing intro.
- **Why:** Satisfies the query instantly and gives AI systems a quotable lead.

## TL;DR block (40–60 words, right after H1)
- 2–3 sentence summary answering the query. Helps readers scan and gives answer engines a clean summary unit.
- **Superseded (2026-12-21):** the old claim "~+33% conversion lift on BOFU pages" was anecdotal/unsourced; do not present it as a tested fact. The TL;DR block remains because it helps readers and writers.

## Question-form H2s with direct answers
- Turn sub-intents into questions as H2s; answer in 2–4 sentences immediately under each.
- **Why:** Matches PAA and conversational query format; each H2 is a standalone citable unit.

## FAQ block (4–8 Q&As) — FAQPage schema optional
- Keep an on-page FAQ for UX — readers and answer engines still read the Q&A. **Don't rely on accordions alone**: high-value questions get dedicated pages only if they pass the PAA value test in `brief-research.md`.
- **Rule:** 4–8 questions, 40–60 word answers. `FAQPage` JSON-LD is **optional** and **never a blocker**: it is still valid schema and Google says it helps Google understand the page, but FAQ rich results ended for all sites in May 2026 and FAQ appearance/report support was removed. Do not promise or measure FAQ rich results.
- If FAQs are present, valid `FAQPage` markup may be emitted; if omitted or skipped, approval is not blocked.

## Definition sentences
- Include at least one "X is…" sentence per key term.
- **Why:** Definition-style sentences are a common extractable format for snippets and AI answers.

## Length matches intent
- Buyer-intent pages can be compact (roughly 400–500 words). Informational pages should be as long as the gaps require — **no 3,000-word fluff**.
- **Rule:** Word count is not a ranking factor; cut anything that doesn't serve a listed sub-intent or missed-SERP-gap. Match the intent rather than a target count.

---

> **Radar notes, October to December 2026.** Merged 2026-12-22. The claims and dates below have NOT been verified against their sources, and the engine does not enforce them unless a rule above says so. Where a note disagrees with the text above, the text above wins.

## PDFs as citable assets
- PDFs with selectable text are indexed, link-followed, and citable in AI Mode (Oct 2026). Whitepapers, reports, and spec sheets in PDF form can earn citations — treat them as citable assets with the same quotable structure (stat blocks, definition sentences) as articles.
- **Rule:** HTML first; PDF as the downloadable companion, never the only version.

## Main content must show effort (Oct 2026)
- Google rates main content — everything directly serving the page's purpose — on effort, originality, talent/skill, and accuracy. Low-effort scaled AI text is explicitly called out.
- **Rule:** every article carries at least one element a template couldn't produce: original data, a worked example, a real opinion, a tested claim. Enforced by the eval gate (see eval-gates.md).

## Discover AI-slop signals + Eligibility Gate (Dec 2026)
- Discover is aligned to Search's **AI-slop signals** with an Eligibility Gate: policy + Quality–E-E-A-T filter (Search Central Live Zurich, Dec 4, 2026). Image size affects thumbnail/CTR.
- **Rule:** content that would fail the main-content effort check fails Discover too — one quality bar for both surfaces. Ship large, honest images; the thumbnail is the click.
