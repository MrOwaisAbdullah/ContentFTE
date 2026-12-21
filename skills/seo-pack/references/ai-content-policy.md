# AI Content Policy

AI-assisted content is allowed when it is genuinely helpful to people. Google's guidance focuses on helpful, reliable, people-first content — not on whether AI was used. The risks are accuracy, scaled low-value output, and lack of accountability.

## Allowed with review
- Use AI for drafting, outlining, research synthesis, and edits when a human (or the console Approvals step) reviews facts, accuracy, tone, and usefulness before publishing.
- Verify names, numbers, dates, quotes, links, and technical claims against cited sources. Fix or remove unsupported claims.
- Add first-hand experience/authorship only from real owner-provided evidence (see `experience-authorship.md`).
- Disclose AI involvement where appropriate (site policy, sensitive topics, or where readers would reasonably expect it).

## Not allowed
- **Mass production of pages primarily to manipulate rankings** — especially many near-duplicate pages answering minor query variations with little value. This falls under scaled-content abuse.
- Publishing unreviewed AI drafts, especially on YMYL topics (health, finance, legal) or with unsupported experience claims.
- Fabricated citations, authors, testimonials, or statistics.
- Auto-generating programmatic pages without unique data; bypassing the publishing-rate caps.

## How ContentFTE implements the human control
- Drafts land in review; the console **Approvals** step is the human control point alongside the quality/eval gate.
- Deterministic checks run before approval: fact-check, source/domain checks, word/FAQ floors, experience claims, unique-data checks for programmatic pages, disclosure for listicles/comparisons, link checks, and spam guardrails.
- Revision loops and scores do not replace human judgment for YMYL or sensitive claims.

## Source note
Google's guidance on AI/generative content and spam policies was rechecked 2026-12-21:
`https://developers.google.com/search/docs/fundamentals/using-gen-ai-content` and
`https://developers.google.com/search/docs/essentials/spam-policies`.
