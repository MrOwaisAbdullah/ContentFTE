// The engine's gate messages in plain words. The strings are the ones lib/quality_gate.py and friends build.
import { test } from "node:test";
import assert from "node:assert/strict";
import { explainReason, explainReasons, type GateTarget } from "../lib/gate-words.ts";

/** [engine message, text the title or fix must keep, target] */
const CASES: [string, RegExp, GateTarget][] = [
  ["the article has no content yet (generate or write it before approving)", /no text yet/, "content"],
  ["draft check 'words' failed (512 vs 900 needed)", /512 words, at least 900/, "content"],
  ["draft check 'tldr' failed", /short answer/, "content"],
  ["draft check 'sources' failed", /sources/, "content"],
  ["draft check 'faqs' failed (1 vs 5 needed)", /1, 5 needed/, null],
  ["draft check 'stale_year' failed", /past year/, "content"],
  ["draft check 'summary' failed (0 vs 160 needed)", /summary is missing/, "seo"],
  ["draft check 'summary' failed (201 vs 160 needed)", /201 characters, 160/, "seo"],
  ["draft check 'internal_links' failed (0 vs 2 needed)", /0, 2 needed/, "content"],
  ["draft check 'external_links' failed (0 vs 1 needed)", /0, 1 needed/, "content"],
  ["draft check 'keyword_usage' failed ([0, 1] vs [2, 2] needed)", /used: 0, 1\. Times needed: 2, 2/, "content"],
  ["freshness: dateModified is set but no substantive content change backs it: recorded before/after content hashes are identical", /update date/, "content"],
  ["disclosure: this listicle page needs an explicit affiliate/sponsorship/ownership disclosure (say who pays or who owns the products being ranked)", /listicle page/, "content"],
  ["programmatic: this programmatic/location page has no unique data or original evidence (meta.unique_data needs >= 20 characters)", /20 characters/, null],
  ["ymyl: this is a health topic; record a named expert or qualified reviewer on the article (meta.reviewed_by) before approving", /health topic/, null],
  ["ymyl: add a plain 'not health advice, consult a qualified professional' disclaimer", /not health advice/, "content"],
  ["near-duplicate of article #4 'Office cleaning' (72% of its phrasing is shared)", /"Office cleaning" \(number 4, 72%/, "content"],
  ["overlaps article #4 'Office cleaning' (40% shared phrasing) - check it is not the same article", /40%/, "content"],
  ["3 numeric/date claim(s) could not be fact-checked: no research is stored for this article", /: 3/, "content"],
  ["5 claim(s) not supported by the research on file: '40%', '2019' (+3 more)", /'40%', '2019' \(\+3 more\)/, "content"],
  ["copied: 34% of the phrasing comes from 'How bins work'", /34% of the wording comes from "How bins work"/, "content"],
  ["review: the text changed after it was judged", /reviewed again/, null],
  ["review: nobody has judged this text yet", /not been reviewed/, null],
  ["review: still under the mark after 3 rounds, so this one is the owner's decision", /3 rounds/, null],
  ["style: 4 em dash(es); announces what comes next instead of saying it", /4 em dash/, "content"],
  ["eval gate: overall 88 < 90", /88 out of 100, 90/, "content"],
  ["eval gate: overall 87 < 90 (reported 95, but the sub-scores average 82)", /87 out of 100/, "content"],
  ["eval gate: missing sub-score: voice", /writing voice/, null],
  ["eval gate: sub-score citability=70 < floor 80", /easy to quote: 70 out of 100, 80/, "content"],
  ["eval gate: 2 guidance item(s) lack falsifiability → regenerate", /unclear advice/, null],
  ["no evaluator sub-scores were recorded for this engine-generated article (the evaluation step was skipped); run the evaluation before approving", /did not get its quality check/, null],
  ["overall quality 88 is below 90 (sub-scores weren't recorded, so the floor can't be enforced)", /88 out of 100/, "content"],
  ["no quality score recorded for this article", /no quality score/, null],
  ["2 broken external link(s): https://a.example/x, https://b.example", /https:\/\/a\.example\/x/, "content"],
  ["1 link(s) could not be verified (site blocks bots)", /: 1/, "content"],
  ["title_length: Title is 72 characters; keep it to 60 or fewer so search results do not truncate it.", /72 characters/, "seo"],
  ["title_keyword_position: Focus keyword 'deep cleaning' does not appear in the title; include it near the front.", /"deep cleaning"/, "seo"],
  ["title_keyword_position: Focus keyword 'deep cleaning' starts at character 41; place it within the first 30 characters.", /comes late/, "seo"],
  ["tldr_length: TL;DR is 90 words; aim for 40-60 so it can be lifted as a standalone answer.", /90 words/, "content"],
  ["question_headings: Only 20% of H2s read as questions; question-style headings with a direct answer underneath are what answer engines quote.", /20%/, "content"],
  ["comparison_table: 'Steam vs shampoo' compares things but has no table; use a real HTML/markdown table (never an image) so crawlers and AI engines can read it.", /Steam vs shampoo/, "content"],
  ["faq_duplicated: The same FAQ content is emitted twice (in the article body and as the FAQ block/schema). Publish it once.", /twice/, "content"],
  ["attributed_numbers: Only 0 line(s) pair a figure with a named source or link (want 2+); unsourced generic prose is what reads as AI filler.", /0, 2 or more/, "content"],
  ["source_domains: Sources cite 1 distinct domain(s); aim for 3+ independent, authoritative ones.", /only 1 website/, "content"],
  ["weak_sources: Most sources are user-generated/social (reddit.com); prefer primary docs, papers or vendor pages.", /reddit\.com/, "content"],
  ["serp gaps: the draft does not cover 2 of 5 gap(s) the brief named: 'pricing'; 'timing'", /'pricing'; 'timing'/, "content"],
  ["discourse: the brief has no real user questions (forums/Reddit); add a Discourse Appendix", /customer questions/, "brief"],
  ["voice: distinctiveness 40 < 60: generic phrasing a reader recognises as filler: 'delve into'", /delve into/, "content"],
  ["links: 12 internal links found; spec caps at 8 — drop the weakest ones.", /12/, "content"],
  ["links: 20 external links found; cap is 10.", /20/, "content"],
  ['links: anchor diversity: these exact-match anchors repeat more than 2x: "cleaning" x4 — rewrite the repeats with varied anchor text.', /"cleaning" x4/, "content"],
  ["answer: the first 120 words do not answer the main question ('office cleaning')", /"office cleaning"/, "content"],
  ["unique: nothing a generic article lacks (own experience, real price, local detail, example, screenshot): the client has supplied none; add it to the brief's evidence, never invent it", /your own business/, "brief"],
  ["unique: nothing a generic article lacks (own experience, real price, local detail, example, screenshot): the draft does not use what was supplied; add it to the brief's evidence, never invent it", /does not use/, "brief"],
  ["source: no source on file for 'Rs 500', '30%' (+1 more)", /'Rs 500', '30%'/, "content"],
  ["citations: 2 source(s) only open a home page: State of E-commerce (https://www.sbp.org.pk), Logistics (https://www.mckinsey.com)", /nobody can check: State of E-commerce/, "content"],
  ["research: off: the article was written without web research", /no sources to use/, null],
  ["research: paused: the article was written without web research", /no sources to use/, null],
  ["research: none: the article was written without web research", /No sources were found/, "brief"],
  ["missing pages: not found on the site, so not linked: https://cms.shop.test/services/", /do not open: https:\/\/cms\.shop\.test/, null],
  ["links: not on the approved domains or cited sources: https://spam.example/a", /spam\.example/, "content"],
  ["offer: this is a client site with no services or products listed; add them to the site's offers", /No services or products/, null],
  ["offer: client posts must link to a service or product the client sells", /No link to a service/, "content"],
  ["image: 1 of 3 image row(s) have no alt text", /1 of 3/, "media"],
  ["image: 2 of 3 image row(s) have no recorded width/height (layout shift risk)", /2 of 3/, "media"],
  ["no original data: no matching brain voice note and no owner evidence on the brief - add a real first-hand note (brain/) or an evidence block to lift this", /your own business/, "brief"],
  ["experience: 1 first-hand experience claim(s) with no brain note or owner evidence behind them: 'we tested it'", /'we tested it'/, "brief"],
  ["code: python block at line 4 does not parse: invalid syntax (snippet line 1)", /line 4/, "content"],
  ["orphan page: no other post links here - add a link to it from a related post or hub", /No other post/, null],
  ["link from this article to related pages that are hard to reach: 'Carpets' (orphan)", /'Carpets'/, "content"],
  ["hub page: link 1+ BOFU/money page(s) (hub → BOFU equity flow).", /main page/, "content"],
  ["guides link 2–3 money pages (found 1) — add 1 more.", /: 1/, "content"],
  ["guides link 2–3 money pages (found 5) — cap at 3.", /: 5/, "content"],
  ["guides link 2–3 money pages — no money targets were provided, so the check is inconclusive.", /could not be checked/, null],
];

test("every known engine message is put in plain words with its numbers and names", () => {
  for (const [reason, keeps, target] of CASES) {
    const item = explainReason(reason);
    assert.notEqual(item.title, reason, reason);
    assert.ok(item.fix, reason);
    assert.match(`${item.title} ${item.fix}`, keeps, reason);
    assert.equal(item.target, target, reason);
    assert.doesNotMatch(`${item.title} ${item.fix}`, /sub-score|—|BOFU|JSON/i, reason);
  }
});

test("an unknown message is shown unchanged, never hidden", () => {
  const reason = "draft check 'brand_new' failed (1 vs 2 needed)";
  assert.deepEqual(explainReason(reason), { title: reason, fix: "", target: null });
  assert.equal(explainReasons(["something else", reason]).length, 2);
});

test("only scores given at writing time are marked as needing a rewrite, and repeats are listed once", () => {
  assert.equal(explainReason("draft check 'tldr' failed").recorded, undefined);
  assert.equal(explainReason("eval gate: overall 80 < 90").recorded, true);
  assert.equal(explainReason("source: no source on file for '4%'").recorded, undefined);
  assert.equal(explainReasons(["draft check 'tldr' failed", "draft check 'tldr' failed"]).length, 1);
});

test("two checks that want the same thing from the owner are one suggestion", () => {
  const both = explainReasons([
    "unique: nothing a generic article lacks (own experience): the client has supplied none; add it to the brief's evidence, never invent it",
    "no original data: no matching brain voice note and no owner evidence on the brief",
  ]);
  assert.equal(both.length, 1);
});
