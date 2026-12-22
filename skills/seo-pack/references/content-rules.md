# Content Rules (operator policy)

Added 2026-12-22. These apply to every site and override looser guidance elsewhere in the pack.

## Topic selection
- Tag every topic **LASTING** (useful in 12 months) or **NEWS** (launch or update).
- Keep 2 LASTING to 1 NEWS.
- For client sites, each topic must link to a service or product the client sells.
- Before writing, check existing pages. If one covers the topic, update it instead of writing a new one.

## Quality gate (block publishing if any fails)
- Answers the main question in the first few lines.
- Has at least one thing a generic article lacks: own experience, real price, local detail, example or screenshot.
  The client supplies it; never invent it.
- Every price, spec and claim has a source.
- No link goes to a domain outside the client's approved list or cited sources.
- A person approves before publishing.

## After publishing (from Search Console)
- Wait 4 weeks before judging a LASTING post.
- Position 8 to 20 with impressions: improve the content.
- Position 1 to 10 with almost no clicks: rewrite title and description.
- Two pages competing for one query: merge and redirect.
- NEWS posts: review after 2 weeks; update if the product changed.

## Monthly report
- Clicks, enquiries and WhatsApp taps first; impressions last.

## How the engine applies them

| Rule | Where | Strength |
|---|---|---|
| LASTING / NEWS tag | `lib/content_rules.py` `topic_type` (keyword words; set `topic_type` to override) | stored on the article |
| 2:1 mix | `lib/ledger.py` `next_keyword`, scheduler brief order | reorders, never drops a topic |
| Client offer link | gate (`content_rules.client_site`) | blocks |
| Existing page | `generate_content` returns `existing_page` | refuses to write |
| Answer first, unique thing, sources, approved links | quality gate | blocks approval |
| A person approves | `lib/scheduler.py` | no auto-approval |
| After publishing | `scripts/post_publish_review.py`, weekly | recommends only |
| Monthly report | `post_publish_review.py --monthly --site <slug> --enquiries N --whatsapp N` | enquiries and taps are typed in |

Site settings: `content_rules: {"mode": "block|warn|off", "client_site": true, "allowed_domains": ["example.com"]}`.
Offers come from the site's brand profile (or `settings.offers`). "Almost no clicks" means CTR under 1%; "with
impressions" means 20 or more in 28 days.

The checks are word-level. They cannot tell whether an answer is good or a source is correct: the person who approves does.
