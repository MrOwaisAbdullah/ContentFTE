# Authority & Internal Linking

## PageRank decay routing
- **Tactic:** Point backlinks at `/services/` and money pages — not the homepage. Authority decays with each click from the link target, so land it where it converts.
- **Why:** Homepage links waste equity; deep links compound on the pages that earn.
- **ContentFTE wiring:** Outreach/link briefs name the target money page, never default to home.

## Anchor text: descriptive, varied, natural
- **Tactic:** Use descriptive, natural internal anchor text that tells a reader what the target page is about. Vary phrasing and avoid repeating the exact same money-keyword anchor across the site.
- **Why:** Exact-match anchor repetition looks manipulative and is limited by the engine anyway. Natural, varied anchors are better for users and crawlers.
- **Rule (matches the code):** Do not reuse the same exact-match anchor text more than **twice**; `lib/linkguard.py` enforces this along with the 3–8 internal links / 1–3 external links hygiene gate. Keep terminology consistent for clarity, but not identical anchors site-wide.
- **ContentFTE wiring:** Draft briefs include target links; eval/linkguard warns/blocks on anchor reuse in code.

## Topical authority compounds
- **Tactic:** Build dense clusters around the money topic. Clusters start ranking for keywords they were never optimized for.
- **Why:** Authority is topical, not page-level. Ten interlinked pages beat one "perfect" page.

## Internal link rules
- Every important page ≤ **3 clicks** from the homepage.
- Hub pages link deliberately to BOFU pages.
- Guides link to **2–3 relevant money pages** and **3–4 related guides**.
- **No dead ends** — every page links onward.
- **ContentFTE wiring:** Eval checks the link map; draft agent gets the target link list in the brief.

## Orphan rescue
- **Tactic:** Find published pages with **<3 inbound internal links** and wire them into relevant hubs/guides.
- **Why:** Orphans don't rank no matter how good they are.

## Niche podcast guesting
- **Tactic:** Appear on niche podcasts in the client's industry.
- **Why:** Earns backlinks, brand mentions, and entity associations LLMs pick up.

## Expert-quote platforms
- **Tactic:** Answer journalist queries on platforms like Featured.com (free tier).
- **Why:** High-authority mentions + links for the cost of an email.

## "Cheap X" modifiers + micro-influencer mentions
- **Tactic:** Target "cheap/affordable X" modifier keywords (weak SERPs, buyer intent); seed product with niche micro-influencers for mentions.
- **Why:** Low-competition entry points that compound into branded search and citations.

## Journalist pitches + niche directories (Dec 2026)
- **Connectively** (journalists seeking expert sources) has a high pitch-acceptance rate — a reliable early backlink/mention channel alongside expert-quote platforms. Pitch with a quotable, specific answer, not a bio.
- **Niche directories:** submit to directories in the client's niche with **rich descriptions** — the description text tells Google (and LLMs) what niche the business belongs to, which feeds entity understanding beyond the link itself.
