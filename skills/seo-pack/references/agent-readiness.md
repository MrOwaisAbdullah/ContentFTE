# Agent Readiness

The site should be consumable by crawlers, LLMs, and autonomous agents — not just human browsers. Treat everything here as optional, low-priority hygiene unless noted; nothing here replaces normal SEO.

## llms.txt (optional, low priority)
- Optionally publish a per-site `llms.txt` at the root describing what the site is, what it offers, key pages, contact/structured facts.
- **Why (honest version):** Google says it does **not** use LLMS.txt for AI Overviews or AI Mode and does not require special AI markup; no search visibility benefit should be expected. It is cheap to publish and can help some agent tooling, and Lighthouse's agentic checks look for it. Do not sell it as a visibility feature.

## Markdown alternates (experimental)
- Optionally publish a `.md` version of an article at a predictable URL (e.g. `/blog/slug.md`).
- **Why:** Some agents and tools prefer clean markdown over parsed HTML. This is **experimental** — not a proven ranking or citation tactic, and not required.

## Image provenance
- Write IPTC `TrainedAlgorithmicMedia` tags on every AI-generated image.
  - XMP attribute: `Iptc4xmpExt:DigitalSourceType =
    http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia`
    (IPTC's own guidance for synthetic media). Carried in a JPEG APP1 XMP
    segment or a PNG `iTXt` ("XML:com.adobe.xmp") chunk.
  - **Why:** Forward-looking provenance signal as engines start handling AI imagery distinctly. Zero cost at generation time.
  - **ContentFTE wiring:** `lib/image_provenance.tag_trained_algorithmic_media`
    runs on every Klein output.

## WebMCP readiness
- Expose key site actions/content via WebMCP-compatible endpoints where the platform supports it.
- **Why:** Lets AI agents interact with the site, not just read it. Optional/future-facing.

## Lighthouse Agentic Browsing checks
- Run the agentic-browsing category checks: can an agent navigate, extract, and act on the page?
- **Why:** Scores the site the way agent-driven traffic will experience it.

## Structured data
- Emit valid `Article` JSON-LD on posts (author/publisher only from real configured values — see `structured-data.md` and `experience-authorship.md`).
- `Person`, `Organization`, `BreadcrumbList` nodes and `sameAs` links (Wikidata, Wikipedia, official profiles) on about/service pages where real data exists.
- `FAQPage` JSON-LD is optional only when the page has FAQs; it is valid for understanding but no longer earns a rich result and is never a blocker. See `structured-data.md`.

---

> **Radar notes, October to December 2026.** Merged 2026-12-22. The claims and dates below have NOT been verified against their sources, and the engine does not enforce them unless a rule above says so. Where a note disagrees with the text above, the text above wins.

## llms.txt evidence (Oct to Nov 2026)
- **Honest framing (Oct 2026 evidence check):** an SE Ranking study across ~300k domains found **no citation correlation** from llms.txt, and Google's AI optimization guide (2026-07) states Search ignores it. Keep it — it's cheap, harmless, and may matter as agent conventions evolve — but **do not present it as a citation driver**. The Markdown alternates and quotable structure below move the needle more. Nov 2026 corroboration: Hawk Academy (394 sites, 12 months) found no difference in AI sessions with llms.txt (ratio 1.01), and a second independent log study (n1n.ai) found crawlers fetched llms.txt only 2% of the time vs 17.5% for per-page `.md` copies — the `.md` alternate is the corroborated path; llms.txt itself remains a non-driver. Corroboration is now decisive (Nov 2026): adlab.ee logged 839 sites for 31 days — exactly **1 llms.txt fetch in 4.3M verified AI-bot requests**; a 6-week split test found zero AI crawler fetches and no citation difference. Format note: llms.txt v2.1 (Nov 28, 2026) allows relative links + optional Base URL, H3 subheadings, and drops the Optional section — if you ship one, ship v2.1.

## AI crawler discovery
- AI crawlers discover content through **standard sitemap.xml and RSS/Atom feeds** (John Mueller, Search Off the Record, Oct 2026) — no special AI-crawler plumbing required.
- **Rule:** keep sitemap.xml complete and fresh, and expose a full-content RSS/Atom feed per site. This *is* the AI discovery path; a stale sitemap starves both Googlebot and AI crawlers equally.

## Agentic commerce readiness (Oct 2026)
- Google's **Universal Cart** (UCP-based, live in US since Oct 15) lets AI surfaces complete purchases natively or hand off the cart. Shopify Direct Checkout is default-on for eligible US stores.
- **Checklist:** product feed complete and current; structured product data valid; checkout reachable by the cart handoff; store eligibility confirmed.
- **Analytics warning:** GA/pixels do **not** fire on Universal Cart direct checkouts — revenue from agentic surfaces is invisible to standard analytics. Track it separately or it looks like traffic that doesn't convert.
- **Why:** Agentic checkout is a new conversion surface; being absent from it is the 2026 version of not being mobile-friendly.

## Meta crawler directives (Oct 2026)
- Meta's Commercial Terms (effective Oct 30) split crawlers: **Meta-ExternalAgent** (training data) vs **Meta-WebIndexer** (AI citations/answers).
- **Rule:** block ExternalAgent, allow WebIndexer in robots.txt — you want citations without donating training data. Note the legal gray area to the client; this is unsettled territory.
- **Why:** Training crawlers and citation crawlers are now different robots with different business consequences.

## robots.txt: crawling vs training (Oct 2026)
- Illyes (Search Central, Oct 22): robots.txt is an **access-preference protocol — it governs crawling, not post-crawl use**. Blocking a crawler stops it fetching; it does not legally or technically dictate what happens to already-crawled data.
- **Rules:** to block a specific AI crawler, target its **user-agent token explicitly** (e.g. `Meta-ExternalAgent`, `GPTBot`) — blanket `Disallow: /` is a blunt instrument that also kills citation crawlers. Google-Extended is Google's own training/grounding control, not a ranking signal. The IETF Content-Usage draft (`train-ai=n`) was unapproved at the time — superseded Nov 2026 by the shared cross-vendor control below. Percent-encode non-English paths in robots.txt.
- **Why:** this sharpens the Meta directive above — blocking a crawler controls its crawling, not its training use. Set client expectations accordingly.

## Two paths for agents (Oct 2026)
- Pichai (Oct 22): AI agents will reach sites **two ways — browsing pages and protocols**. Protocols scale better but take longer to standardize; browsing is here now.
- **Rule:** keep pages agent-browsable regardless of robots rules — Google's user-triggered agent fetcher generally **ignores robots.txt** (it's acting on a user's behalf, not crawling). Keep tracking UCP and WebMCP as the protocol path matures.
- **Why:** robots.txt is not an agent firewall. If a page can't be browsed by an agent, it can't be cited, quoted, or bought through one.

## Shared AI-training control (Nov 2026)
- Google, Microsoft, OpenAI, and Anthropic announced a shared AI-training opt-out, `__usage_ai-training`, on Oct 30 (Search Central blog + IETF draft) — this supersedes the Oct 2026 note above that the IETF draft was unapproved.
- **Rules:** Google will treat the shared opt-out as Google-Extended from early 2027. Microsoft splits training vs grounding and retires NoArchive/NoCache on **Mar 1, 2027**. Build client training controls around the shared control; keep per-crawler user-agent tokens for anything it doesn't cover.
- **Why:** one opt-out honored by all four major AI providers replaces four vendor-specific mechanisms — cheaper to implement, easier to audit.

## Check each AI crawler individually (Nov 2026)
- Mueller (Oct 2026): technical SEO stays relevant for AI search — AI crawling is "another flavor of technical SEO", and AI crawlers request by intent (training vs fresh).
- **Rule:** check each AI crawler's access and robots.txt rules individually as part of technical audits — one crawler's behavior says nothing about another's.

## Terms of service can bar AI agents (Nov 2026)
- United Airlines terms (Nov 11): AI agents need **written permission**; bars AI use of fares/schedules/pricing data for training, fine-tuning, or grounding. Search indexing is exempt. Personal agents publish no user-agent for robots.txt to name. Amazon (Sept) and eBay (Jan) have similar agent-permission terms.
- **Rule:** check a client's — and its data sources' — terms of service before deploying agent access. Robots.txt is not the only gate; a contract can bar agents that robots.txt can't even identify.
- **Why:** the agent-permission layer is moving from robots.txt into contracts, and a ToS violation is a legal exposure, not a crawl setting.

## Google-Agent allow guide (Nov 2026)
- Google's allow guide (Nov 17, 2026): verified **Google-Agent** requests skip bot challenges. Verify via UA containing "Google-Agent" + IP in `user-triggered-agents.json` + Web Bot Auth signature.
- **Rules:** the allow rule must **outrank** managed bot/AI-agent blocks; cover on-site search, filters, cart, booking, and XHR/GraphQL/API endpoints — not just the homepage. Google-Agent generally ignores robots.txt; per-IP rate limits on shared pools are a failure mode. No ranking/citation benefit is claimed.
- **Why:** agent traffic that hits a bot wall can't browse, cite, or buy — the allowlist is what keeps the agent path open.

## Crawler rules update: APIs-Google and pageburst ignore robots.txt (Nov 2026)
- Crawler docs (Nov 23, 2026): **APIs-Google moved to user-triggered fetchers** — it ignores robots.txt, and the prior robots.txt block method was removed (fix any hardcoded UA string missing the semicolon). **pageburst** (Google Ads renderer) also ignores robots.txt and uses a browser-like UA without "Googlebot" — verify via `special-crawlers.json` or rate-limited-proxy reverse DNS. Five other special-case crawlers and six user-triggered fetchers likewise generally ignore robots.txt.
- **Rule:** robots.txt cannot control these fetchers — do not promise clients it can. Use server-side controls (auth, rate limits, WAF rules) where access must actually be restricted.

## Structured data feeds an entities pipeline, not query-time JSON-LD (Dec 2026)
- Search Central Live Zurich (Dec 4, 2026): AI Mode does **not** read raw JSON-LD at query time — structured data feeds an indexed-entities pipeline. "Good SEO is still good GEO." Cross-page `@id` return policies are "coming soon."
- **Rule:** keep supported schema types accurate and consistent across pages; don't expect query-time schema tricks to move AI answers. Entity consistency beats schema volume.

## Cloudflare page-insights sharing defaults on Jan 15, 2027 (Dec 2026)
- Cloudflare's "Share site/page insights" turns **default-on for existing sites Jan 15, 2027** (new sites already in since Dec 8): URL/status/change metadata shared with participating AI/search services, no page contents, opt-out per domain. Cloudflare-Verifier ignores wildcard robots disallow.
- **Rule:** decide per client domain **before Jan 15** — opt in deliberately or opt out explicitly; don't let the default decide. Document the choice in the site audit.

## Google Cloud vs Search on llms.txt (Dec 2026)
- Google Cloud's blog recommended Markdown + llms.txt for AI crawlers on Dec 15, 2026 — then **removed it Dec 20**. It contradicted Search guidance (no machine-readable AI files needed for Search/AI features).
- **Rule:** the llms.txt reframe stands unchanged — cheap future-proofing, not a citation driver. A removed Cloud-division post is not evidence; Search Central guidance governs.
