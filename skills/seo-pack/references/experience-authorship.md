# Experience & Authorship

E-E-A-T signals should be real and verifiable — especially Experience and Authoritativeness/Trust. Never invent an author, credential, test, or first-hand detail.

## Named authors (only when configured)
- Use a real named author configured on the site (identity/settings or a supplied author profile). Do not fabricate a name, title, bio, or credentials.
- Display byline, role, and a link to an author/about page. Add a `Person` node in JSON-LD (`author`) with `name`, `url`, `sameAs` (official profiles) only where real values exist.
- If no author is configured, omit the author node/bylines rather than filling a placeholder.
- **ContentFTE wiring:** `lib/geo.person_node` / `identity_from_settings` read configured identity; `_schema_extra` adds Person only from site identity. Generation prompt receives the configured author when present.

## First-hand experience (only from real evidence)
- Experience claims ("I tested…", "in my pipelines…", "we ran this for a client…") must come from owner-provided evidence, voice notes, or an evidence block on the brief. Never write them from imagination.
- When evidence exists, use it concretely (numbers, versions, steps, outcomes) with attribution.
- When no evidence exists, write neutral, verifiable third-person guidance and do not claim personal testing.
- **ContentFTE wiring:** `lib/experience.py` assesses claims against voice notes/owner evidence; the quality gate warns on "no original data" and blocks unsupported experience claims by default (`EXPERIENCE_GATE=block`). The draft brief/prompt includes configured author and owner evidence when available.

## About and editorial pages
- Maintain an About page, author pages, contact/editorial policy, and an "how we test/review" page where relevant. These give users and search systems context on who is responsible for the content.
- Update them when authors or review processes change.

## Trust signals
- Cite primary sources with dates; show last-reviewed/updated dates honestly.
- Disclose affiliations, client relationships, sponsorships, and affiliate links.
- Correct errors visibly; keep contact information accurate and consistent with other profiles.
