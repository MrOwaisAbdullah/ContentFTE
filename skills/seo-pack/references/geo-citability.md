# GEO / Citability

## Question-based citability scoring
- **Tactic:** Score each passage: is it self-contained? attributed? concise enough to quote? Aligned with Google's AI Optimization Guide.
- **Why:** LLMs cite passages, not pages. Uncitable passages = uncited page.
- **Rule:** New eval sub-score. Revision agent rewrites low-citability passages until they pass.

## Quotable stat blocks
- **Tactic:** Put key statistics in standalone sentences with the number first: "73% of…". One fact per sentence.
- **Why:** Numbers-first, single-fact sentences are the unit AI systems lift verbatim.

## "Best X for Y" self-first listicles — SUPERSEDED (Nov 2026)
- **Was:** Publish well-researched "Best X for Y" pages where the client ranks first — a small fraction of total output. Neutral-toned, competitors linked, factual and sourced. "Best X" listicles were among the most-cited page types by AI assistants.
- **Why superseded:** Google told brands to "Stop the 'Top 10' listicle" (Think with Google, Nov 19, 2026) and lead with first-hand expertise; Lily Ray's AIO tracking (SEJ, Nov 20) shows self-ranking listicles are a known, Google-watched pattern ("listicles calling yourself the best expert"); Mueller warned (Oct 2026) mass-scaled listicle strategies will be caught. The November 2026 core update confirmed as the "Panda-style" update — templated/scaled blog content lost.
- **Rule (replaces the tactic): listicles only with first-hand expertise** — original testing, real data, a named human who did the work. Self-first ranking without that is forbidden output.
- **Collapse evidence (Dec 2026):** self-promoting "best" lists fell from **37% to 2%** of AI Overview links; product and home pages are now the primary link target. The supersede is vindicated by the data — citation effort belongs on product/service/home pages with extractable facts, not on listicles.

## Win-announcement posts
- **Tactic:** Publish client wins, case results, milestones as news-style posts.
- **Why:** Fresh, factual, entity-rich content that both search and LLMs pick up.

## Press releases (keyword discipline)
- **Tactic:** Keyword in the release title, subhead, and opening paragraph. Distribute via wire (e.g. AB Newswire, $6–80 tiers).
- **Why:** Press releases earn both search visibility and LLM citations for entity queries.

## Query fan-out pages
- **Tactic:** Build pages for the sub-queries LLMs fan out into (from brief research), not just the head query.
- **Why:** You win the citation by being the answer to the question the AI actually asks.

## Google Preferred Sources + Bing AI Performance
- **Tactic:** Enroll in Google Preferred Sources where eligible; mine Bing AI Performance data for citation gaps (queries where competitors get cited and you don't).
- **Why:** Shows exactly where your citability is losing.

## AI response link formats (Oct 2026)
- **What changed:** Google now places inline links higher and more frequently in AI Mode / AI Overviews, is testing a top "official sites" section for task queries, and is expanding timely-article carousels (Preferred Sources).
- **Tactic:** Inline links are the primary citation surface now. Answers earn the link only when the surrounding text is directly relevant to the linked claim — text-proximate relevance, not just page-level relevance. Enroll eligible sites in Preferred Sources and keep them as the deep-link recommendation for timely content.
- **Why:** Citation placement moved from footnotes to inline — the quotable passage *is* the link anchor now.

## Weighting Google AI surfaces above ChatGPT (Oct 2026)
- **Dataset:** Haynes (Oct 23, 100 sites / 145M sessions) — ChatGPT drives **0.62%** of Google organic sessions, and LLM referral growth has plateaued since Aug 2025. ChatGPT visitors convert at a higher rate (13.8% vs 3.02% organic) but Google still drove **96.5% of conversions**.
- **Rule:** weight Google AI surfaces (AI Overviews, AI Mode) above ChatGPT citations in strategy and reporting. Report ChatGPT honestly: **high-intent, low-volume** — a quality channel, not a traffic replacement. Never let GEO reporting imply ChatGPT volume rivals Google's.
- **Why:** GEO enthusiasm without volume honesty misleads clients and misallocates effort.

## AI share-of-voice tracking
- **Tactic:** Monthly, prompt ChatGPT / Gemini / Perplexity / AI Overviews / AI Mode with category questions; record brand-mention share over time.
- **Rule (Oct 2026): test both tiers.** Gemini 4 Argon serves paying subscribers in AI Mode while free users get Flash-class models — answers differ by tier. Run share-of-voice prompts on free AND Pro/Ultra AI Mode.
- **Attribution caveat (Oct 2026):** ChatGPT's inline links lost their UTM tags Oct 8–15 (OpenAI-confirmed bug, fixed Oct 15), so ChatGPT visits reported as Direct in GA4 for that window. Annotate the window in reports; count UTMs, not referrers, when attributing AI traffic.
- **Why:** The GEO equivalent of rank tracking — the metric retainer clients actually care about.

## Mentions + extractable facts (Nov 2026)
- **Dataset:** Ahrefs, 75,000 brands (DR > 40) — branded web mentions correlate **0.664** with AI Overview visibility, vs branded anchor 0.527, branded search 0.392, domain rating 0.326, referring domains 0.295, **backlinks 0.218**. Top-quartile brands earned 169 AIO citations vs 14 for the second quartile. AIO-cited URLs in the top 10 fell 76% (Jul 2025) → 38% (Mar 2026).
- **Rule:** authority is the entry ticket; citations are won at **passage level by verifiable facts**. Write self-contained passages with subject-predicate-object facts and measures (numbers, dates, named entities). Earn branded mentions tied to problems solved — press, partners, directories, community — not just links.
- **Why:** backlinks alone no longer move AI visibility. A brand nobody mentions is a brand AI answers don't cite.

## ChatGPT Business Hub (Nov 2026)
- **What changed:** OpenAI's Business Hub beta opened Nov 10 — claim and verify a business, then Insights show aggregated mentions, website clicks, and discovery topics over the past 28 days.
- **Rules:** a mention counts only when ChatGPT references the business's **website** — brand name alone doesn't count. Claiming does **not** guarantee visibility, and clicks are not confirmed visits.
- **Tactic:** adopt as a first-party measurement source for any client with a claimed business; it replaces UTM/referrer forensics for ChatGPT traffic where available. Keep the UTM caveat for unclaimed periods and other assistants.
- **Why:** the first native ChatGPT analytics surface — the GEO equivalent of Search Console, in beta.

## Model-change log (Nov 2026)
- **What changed:** Gemini 4 Hydrogen became the AI Mode default Nov 12 (all users, worldwide), replacing Gemini 3.5 Flash. Argon (Pro/Ultra, Oct 13) and Carbon (Ultra, Nov 10) remain tier options. Citation data now spans a model change two days into the November core update.
- **Rule:** log the model behind every share-of-voice reading. Readings from either side of a model change are not comparable — re-baseline after the change.
- **Why:** answers (and citations) shift with the model; undated readings misattribute model effects to content effects.

## Attribution caveat: GSC Generative AI bug, Nov 9–11 (Nov 2026)
- Google's GSC Generative AI performance report had a **logging error Nov 9–11** that decreased impressions — data only, no performance impact. It overlaps the core-update start (Nov 10).
- **Rule:** annotate Nov 9–11 in any AI-visibility report; do not read the dip as a traffic or citation loss.

## Identify Google Search traffic — referrers (Nov 2026)
- New Google help doc (Nov 12): referrer values for Google Search traffic — google.com origin, Android app `android-app://com.google.android.googlequicksearchbox`. Discover and Images share the same referrer; no referrer in private mode or new-tab searches; client-side redirects can drop gclid.
- **Rule:** use referrer + UTM forensics for Search traffic attribution, but note the doc does **not** cover AI Mode/AIO and there is no search-appearance split for AIO clicks — AIO attribution stays UTM/referrer forensics.

## Citation churn: measure frequency, not presence (Nov 2026)
- **Dataset:** Ahrefs tracked ~37,500 day-one citations across 5 tools for 20 days — **~75% of dropped citations returned**, ~50% within 3 days. Mentions are more stable than citations; cited pages that also rank in Google keep citations longer.
- **Rule:** report citations as **7-day frequency** ("cited X of last 7 days"), never single-day presence. Track mentions separately from citations. Don't edit a page until its citation has been missing 2–3 weeks, and never credit a single comeback to an edit.
- **Why:** single-day citation readings are noise; reacting to them burns revision budget on churn that resolves itself.

## Search Analytics API: branded + multimodal filters (Nov 2026)
- The Search Analytics API (Search Central blog, Nov 16) now exposes **branded-queries** (`brandedClassification`), **web multimodal** (`type: webMultimodal` — Lens/Circle-to-Search), and multi-country/device `filterLists`.
- **Rule:** segment share-of-voice branded vs non-branded via `brandedClassification`; track `webMultimodal` separately — visual-search demand is a different intent pool.

## Model-change log: Carbon and Neon (Dec 2026)
- Gemini 4 Carbon reached **Pro subscribers Nov 16** (was Ultra-only), and AI Mode **stopped showing which model it uses** in the header. Gemini 4 **Neon** entered AI Mode for Pro/Ultra on Dec 3.
- **Rule:** since the UI hides the model, record **tier + date** for every share-of-voice reading; re-baseline after each model change (see model-change log above).

## How AI sources are selected: the 4-step model (Nov 2026)
- Google's Search Central Ranking Hub (Nov 24) documents generative-AI attribution: **(1)** ranked-results snippets → **(2)** query fan-out → **(3)** grounding/corroboration → **(4)** display balancing relevance, quality, and diversity. A customized Gemini runs on core ranking/retrieval/quality systems.
- **Rule:** no special AI tags, schema, or llms.txt are needed — pages must be **indexed and snippet-eligible**. Optimize for the ranked-results layer first; fan-out and grounding reward the quotable, corroborated passage.
- **Why:** this is Google's own description of the citation pipeline — the closest thing to a spec the GEO side has.

## Track citation share, not raw counts (Nov 2026)
- **Dataset:** Indig/HubSpot AI Search Sensor, ~210M prompt runs — citations, mentions, and referrals **do not move together** (Perplexity citations/prompt +80% while referrals fell 14%; citation-referral correlations negative: ChatGPT -0.36, Gemini -0.53, Perplexity -0.58). Model releases shift the denominator overnight (ChatGPT 5.6: +51% cited URLs/prompt).
- **Rule:** report **share** (your citations ÷ all citations), never raw counts. Log model/interface releases as algorithm updates in every AI-visibility report.

## GSC generative AI clicks and CTR (Dec 2026)
- Search Console's generative AI reporting gained **clicks + CTR, query groups, impression share, and property groups** (Dec 1, 2026) — first-party AI click data, meeting the UK CMA Dec 3 deadline (directory-level grounding controls from Dec 3; page-level Mar 3, 2027).
- **Rule:** AI click performance is now measurable in GSC directly — use it as the primary AI-traffic source; UTM/referrer forensics become the cross-check, not the method.

## Favorites: Preferred Sources + Follows merged (Dec 2026)
- Google merged **Preferred Sources and Follows into Favorites** (Dec 1–4, 2026): favorited sites get a badge and a likelier supporting link in AI Mode/AIO; Search Profile carries the creator trail.
- **Rule:** enroll every client site in Favorites and promote the favorite action to existing audiences — a favorited site is a preferred citation source.

## AI click share and CTR by page type (Dec 2026)
- **Dataset:** Siege, 143 sites — AI features take **13.6% of Google clicks** (AI +1% vs traditional -14%); median AI CTR 1.07% vs 1.46% web, but **blog/guides get +40% AI CTR**. Haynes' own-site data: AI share 7.8% → 19.8% (Jun→Nov); freshness 2.0% vs 0.3% AI CTR; YouTube 24.7% of brand AI clicks.
- **Rule:** expect AI CTR to vary by page type — guides and fresh content over-perform; don't benchmark a service page against a guide's AI CTR.

## Search Console API: generative AI data (Dec 2026)
- The Search Console API serves **generative AI data** (`scope=generativeAi`: clicks/impressions/CTR, history from May 18, 2026; no position or query breakdown), plus platform properties in API/BigQuery (Dec 9, 2026). GA4 shows the same metrics.
- **Rule:** pull AI performance into the standard data quartet via API — no manual GSC exports for AI reporting.

## GEO style tactics decay; mechanical fixes endure (Dec 2026)
- **Dataset:** NeurIPS paper — the 2024 style tactics (adding stats, quotes, citations for style's sake) are **~flat on newer models**. Mechanical fixes raised citation in every experiment: page fetchable, the missing fact present, answer up top (gains 6–12 points outside the lab vs 23 in it).
- **Rule:** spend GEO effort on fetchability, completeness, and answer-first structure — not on style decoration. (Lab keyword stuffing beat style tactics, but the lab had no spam filter — that is gray, do not adopt.)

## ChatGPT Business Hub: service businesses + verification (Dec 2026)
- The Business Hub expanded to **service businesses** (Dec 11, 2026) with DNS/meta/file/Cloudflare verification and custom date ranges — extends the November beta section above.
- **Rule:** claim and verify every client business (service businesses included); use the verification method that fits the client's stack.

## Model-change log: Helium (Dec 2026)
- Gemini **Helium** entered AI Mode for Pro/Ultra on **Dec 18, 2026** — re-baseline share-of-voice readings from that date; record tier + date (the UI still hides the model).

## UK fair-ranking notice caveat (Dec 2026)
- UK CMA fair-ranking rules took effect **Dec 17, 2026**: ranking (including AI Overviews/AI Mode) must be objective and non-discriminatory, with advance-notice periods for significant changes; reporting starts January 2027.
- **Rule:** UK-facing AI-visibility changes now come with regulatory notice — log announced changes with their notice dates; a sudden UK-only shift may be a compliance change, not a quality signal.

## AI visibility metrics don't reconcile — measure each in its own terms (Dec 2026)
- GSC clicks, Bing citations, and ChatGPT mentions measure **different things** and routinely disagree. GSC retains only **16 months** — generative AI data ages out.
- **Rules:** report each metric in its own column with its own definition; never blend them into one "AI visibility" number. **Export GSC generative AI data on a schedule** (monthly) before the 16-month window eats the baseline.

## Prompt-like query mining from Search Console (Dec 2026)
- Long, question-shaped queries are how people prompt AI search — and the client's own GSC data already shows which ones the site appears for.
- **The filter:** GSC → Performance → Search results → Add filter → Query → Custom (regex) → `^(\S+\s+){7,}\S+$` (queries of 8+ words).
- **The play:** pick the queries with **high impressions and low clicks** — demand proven, answer missing. Add a **direct answer** to the page that already ranks for them (don't write a new page; the ranking page is the asset). Direct answer first, then depth — same citability rules as above.
- **Agency use:** run it on every client before the monthly call; the fix list comes from the client's own search data, not a generic audit. If the client asks how ChatGPT answers those same questions, check the AI responses live and compare against the page's answer — gaps become next month's fixes.
- **Engine use:** feed the mined queries into the brief as the question set the article must answer; high-impression/low-click queries on existing pages become refresh targets (see refresh-decay.md).

## Getting into the "best [category]" lists AI assistants cite (Dec 2026)
- AI assistants answer "best [category]" prompts from a small set of recurring listicles. Being in those lists is a citation channel of its own — separate from ranking your own pages.
- **Find the lists, three ways:**
  1. Prompt ChatGPT (and peers) with "best [category]" and note which competitors get recommended.
  2. Put each recommended competitor into Ahrefs → Backlinks → filter best links only → sort by domain rating. The "N best [category] in [year]" listicles surface; run several competitors and the same lists recur — those are the ones that matter.
  3. Inspect the assistant's own searches: copy the conversation slug after `/c`, open DevTools → Network, paste the slug as a filter, refresh, open the matching response, and search it for `queries` — that reveals the exact searches the assistant ran (fan-out queries, sometimes brand names). Paste those queries into Google to find more best-lists, including ones that don't mention every brand searched.
- **Earn inclusion:** pitch the writer with first-hand evidence (real testing, data, a genuine differentiator). A well-known brand omitted by oversight often gets added on merit when the writer is shown the gap. Paid inclusion is gray — see gray-policy.md; never undisclosed.
- **Use the language:** the assistant's own search queries are the phrasing to mirror in your pages and briefs — it is literally what gets searched on the user's behalf.
- **Your own list:** few, preferably not on your own domain. If it is on your site: disclose that you rank yourself, stay objective, link competitors, and show actual testing (the superseded-listicle rule above still governs — first-hand expertise or don't publish).
- **YouTube counts:** video "best [category]" listicles are a strong citation surface for AI answers — treat recurring ones like the written lists: get included, or publish a genuinely tested one.

## When LLMs search, and where (Dec 2026)
- **Search-trigger rule:** prompts about "what's true right now" trigger a web search; "how things work / what it means" usually doesn't. Time-sensitive and commercial prompts are the citable surface.
- The searches run mostly against **Google** — ranking there is still the entry ticket to LLM citations. **Perplexity shows its searches openly** (no DevTools needed) — use it as the fast fan-out research shortcut.

## Targeting fan-out searches (Dec 2026)
- For each fan-out search found (see listicle section above): a **dedicated page** for high-value ones (exact phrasing in title, meta, URL, H1, first sentence), an **H2 section** in a semantically similar page for the rest, and the phrasing reused in **social posts**. Interlink, and earn links to the dedicated pages. A dedicated page still has to pass the value test and caps in `brief-research.md`; otherwise answer on an existing page.
- **Reputation defense:** if an AI assistant repeats false negative claims about a brand, inspect what it searches, then target those exact searches with true, positive content across media types until the sources it reads change.

## Measuring AI referral traffic in GA4 (Dec 2026)
- Explore → free-form: dimensions **session source/medium + page path**, metrics **views + entrances**, nested rows, filter session source/medium matching regex:
  `.*chatgpt.*|.*openai.*|.*perplexity.*|.*gemini.*google.*|.*copilot.*|.*claude.*|.*mistral.*|.*meta.*|.*jasper.*|.*deepmind.*`
- Shows which pages AI surfaces actually send people to — pattern-match what works. Cross-check against GSC generative AI clicks (metrics still don't reconcile; report separately).

## YouTube as citation surface (Dec 2026)
- YouTube is the **most-cited site in AI search** and the most-clicked site on Google. Every substantive page deserves a video counterpart.
- Put target prompts in the **title, description, and spoken transcript**. Repurpose Shorts across TikTok, Reels, LinkedIn, and Facebook — each surface is another citation source.

## Company updates vs self-listicles (Dec 2026)
- **Positive company updates** (awards, milestones, launches) can be published without limit — they feed branded-prompt answers. **Self-promotional best-of listicles stay sparing** and under the first-hand-expertise rule above; the December collapse data (37%→2%) is what happens to the undisclosed kind.
- Press releases work the same branded surface: a wire release with true, specific claims gets cited for branded and non-competitive prompts and shortens sales cycles. Claims must be verifiable — invented ratings fail the explain-it-to-the-client test.
