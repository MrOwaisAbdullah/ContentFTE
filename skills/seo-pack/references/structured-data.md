# Structured Data (2026)

Use JSON-LD (`<script type="application/ld+json">`) for the schema that is accurate for the page. Never invent data just to populate a field.

## What still produces a result or is useful
- **Article / BlogPosting:** still broadly useful for understanding and some search features. Include `headline`, `url`, `datePublished`, `dateModified`, `author` (only with a real named author), `publisher` (real organization/site), and `image` (with real URL and dimensions where known).
- **BreadcrumbList:** useful for showing site hierarchy; only include real breadcrumb paths.
- **Organization / Person:** useful for entity understanding; use real names, URLs, logos, and `sameAs` links to official profiles.
- **Product / Review / AggregateRating:** only where the page genuinely contains products/reviews and the data is real and visible. Follow Google's eligibility rules; don't fake ratings.
- **Event / LocalBusiness / JobPosting / Recipe / VideoObject etc.:** use where the page matches the type and requirements.
- **FAQPage:** still valid schema for understanding the page, but **Google ended FAQ rich results for all sites in May 2026** (related report/API support removed later in 2026). It no longer earns a visible FAQ result; don't promise or measure one. Optional, never a blocker.
- **HowTo:** rich results were deprecated/removed by Google; the markup may still be understood but do not expect HowTo rich results. Don't build content strategy around it.

## Rules
- Only include properties with real, visible values. Omit unknown fields rather than placing placeholders.
- Keep schema consistent with the visible page (dates, author, headline, image, ratings).
- `dateModified` should reflect a real substantive edit, not a date-only bump.
- Don't mix conflicting types or duplicate conflicting nodes. Validate with Schema Markup Validator / Rich Results Test where useful (remember Rich Results Test won't show FAQ rich results anymore).
- **ContentFTE wiring:** `lib/geo.py` builds the Article graph (`article_schema`, `build_article_graph`) and optional FAQPage; `lib/wordpress.py`, `lib/custom_site.py`, and the Sanity adapter embed JSON-LD. Author/publisher omit when not configured; `headline` is capped at 110 characters.
