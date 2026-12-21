# Update Radar

SEO, AEO, and GEO change constantly — Google core updates, AI Overview behavior shifts, new markup specs, new proven tactics. This pack stays useful only if it stays current. The radar is the process that keeps it current.

## How it works

1. **Watch (scheduled, weekly):** `lib/update_radar.py` runs weekly (`scripts/update_radar.py`, started by the engine's job loop) over the official pages and feeds listed below and reports which changed. It detects change; it does not judge it, and it does not search the web for analyst commentary. The original design: a scheduled job scans the sources below plus web search for confirmed Google algorithm updates, Search Central guidance changes, AI search behavior changes (AI Overviews, AI Mode, ChatGPT search, Perplexity, Gemini), schema.org / llms.txt spec changes, and newly proven tactics with evidence.
2. **Digest:** each run produces a short brief — what changed, why it matters for ContentFTE, and proposed pack edits written as precise instructions. Include the source URLs and dates.
3. **Approve:** nothing is merged on digest alone. The operator reviews and approves; approved changes get written into the relevant reference file with source + date, and the change is recorded in the `SKILL.md` changelog.
4. **Retire:** when an update invalidates a tactic, the old text is marked superseded with the reason and date — never silently deleted.

## Sources to watch

- Google Search Central Blog (RSS) — official guidance, the highest authority
- Google Search Status Dashboard — confirmed ranking updates and incidents
- Google Search Central docs (helpful content, spam policies, structured data, AI features, dates)
- Search Engine Roundtable (RSS) — update chatter and early detection
- Search Engine Journal / Search Engine Land (RSS) — news and analysis
- Analysts: Marie Haynes, Lily Ray, Glenn Gabe — update impact analysis
- AI search: OpenAI / Google / Perplexity announcements affecting answers and citations
- Specs: schema.org releases, llms.txt convention changes

## What qualifies for the pack

- **Google-confirmed** changes and guidance → merge promptly.
- **Analyst consensus** across 2+ independent sources → merge with attribution.
- **Single-source claims or anecdotes** → note as "unverified, watching" — never as established tactic.
- **Tactics that contradict Google guidance** → gray-policy review first (see `gray-policy.md` and `spam-guardrails.md`).

## Cadence

- **Weekly scan** (Monday mornings) — the scheduled digest.
- **Ad-hoc** — after any confirmed major Google update, run an extra scan immediately; core updates can invalidate tactics overnight.
- **Monthly review** — recheck Google's own pages for the facts the pack relies on (title/date/snippet guidance, FAQ structured data status, AI features, spam policies, Core Web Vitals), and record the date, URLs, and result in the `SKILL.md` changelog. Do not claim a source was checked unless it was fetched. This replaced the earlier "recheck both creators' material" wording.

## ContentFTE wiring

The radar feeds the skill pack; the skill pack feeds the brief, draft, and eval agents. When a Google update changes the rules, the path is: radar digest → operator approval → pack update with source/date → changelog → agents behave differently on the next run. No prompt rewrites needed. Proposed changes must go through the same approval before edits are merged into `skills/seo-pack/`.
