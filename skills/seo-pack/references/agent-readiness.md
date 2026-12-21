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
