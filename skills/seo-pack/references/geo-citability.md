# GEO / Citability

Citability here is a **writing-quality heuristic** for passages that answer engines and LLM users can quote. It is not a Google requirement: Google says AI Overviews/AI Mode use the same index and ranking systems and need no special optimization or markup. Write well for people and structure answers so they are easy to understand and cite.

## Question-based citability scoring
- **Tactic:** Score each passage: is it self-contained? attributed? concise enough to quote? Does it directly answer the heading's question?
- **Why:** LLMs tend to lift passages, not whole pages. Uncitable passages are less likely to be quoted.
- **Rule:** Eval sub-score and revision target. Revision agent rewrites weak passages until they pass. Treat it as a heuristic warning/score, not a claim that Google requires it.

## Quotable stat blocks
- **Tactic:** Put key statistics in standalone sentences with the number first: "73% of…". One fact per sentence.
- **Why:** Numbers-first, single-fact sentences are easier to extract verbatim. Cite the original source and date.

## "Best X for Y" self-first listicles
- **Tactic:** Publish well-researched "Best X for Y" pages where the client may rank first, only as a small fraction of total output. Must be neutral-toned, include comparable options, link competitors, stay factual and sourced, and reflect real testing/evidence.
- **Required disclosure:** Clearly disclose the client relationship on any list mentioning the client. Undisclosed self-promotional lists are forbidden (see `spam-guardrails.md`). The list must stand on its own value, explain who each option is best for, and include first-hand evidence where claimed.
- **Why:** "Best X" listicles are heavily cited by AI assistants and searched by buyers. Review/spam guidance requires ranked lists to be useful on their own, not thin promotion.

## Win-announcement posts
- **Tactic:** Publish client wins, case results, milestones as news-style posts.
- **Why:** Fresh, factual, entity-rich content that readers and search systems may pick up. Keep claims verifiable and avoid inflated promotional copy.

## Press releases (keyword discipline)
- **Tactic:** Keyword in the release title, subhead, and opening paragraph. Distribute via a legitimate wire (e.g. AB Newswire).
- **Why:** Press releases can earn search visibility and entity mentions for company news. They are not a link-building shortcut; keep links editorial/earned.

## Query fan-out pages
- **Tactic:** Research the sub-queries users/LLMs fan out into (Google documents query fan-out), then cover them as sections or pages where intent differs.
- **Why:** Being the best answer to the questions behind a query helps you get cited.
- **Guardrail:** Do not mass-produce one page per query variation for rankings — the scaled-content-abuse policy names that pattern. New pages must pass the PAA/value tests in `brief-research.md`.

## Measurement: Search Console + AI share-of-voice
- **Search Console:** Use the **Generative AI performance report (Search)** where available in Search Console for AI-feature impressions/clicks, in addition to normal Performance queries, to see what is actually earning traffic/citations. (Report availability varies by property.)
- **Google Preferred Sources:** Enroll where eligible.
- **Bing AI Performance:** Mine Bing data where available for citation gaps.
- **AI share-of-voice tracking:** Monthly, prompt ChatGPT / Gemini / Perplexity / AI Overviews / AI Mode with category questions; record brand-mention share over time. This is the closest equivalent to rank tracking for AI answers.
