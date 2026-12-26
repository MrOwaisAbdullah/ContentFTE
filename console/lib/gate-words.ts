/* Pure: the engine's gate messages in words a shop owner can act on (tests/gate-words.test.ts).
   Sources: lib/quality_gate.py, style_check.py, review.py, content_rules.py, ymyl.py, aeo_lint.py, eval_gate.py, linkguard.py, code_snippets.py
   and sdk/service_core._content_checks. A message with no rule here is shown unchanged, never hidden. */

export type GateTarget = "content" | "brief" | "seo" | "media" | null;

export type GateItem = {
  title: string;
  fix: string;
  target: GateTarget;
  /** A score given when the article was written: a hand edit does not change it, only a rewrite scores it again. */
  recorded?: boolean;
};

type Words = Omit<GateItem, "recorded">;
type Rule = [RegExp, (m: RegExpMatchArray) => Words];

const say = (title: string, fix: string, target: GateTarget): Words => ({ title, fix, target });

const REWRITE = "Add it in the text, or press Rewrite.";

/** "(2 vs 3 needed)" from a failed draft check. */
const counts = (detail: string | undefined): [string, string] | null => {
  const m = /^ \((.*) vs (.*) needed\)$/.exec(detail || "");
  return m ? [m[1].replace(/[[\]]/g, ""), m[2].replace(/[[\]]/g, "")] : null;
};

const DRAFT: Record<string, (c: [string, string] | null) => Words> = {
  words: (c) => say(c ? `The article is too short: ${c[0]} words, at least ${c[1]} needed` : "The article is too short", "Add more useful detail, or press Rewrite.", "content"),
  tldr: () => say("There is no short answer at the top", `Start the article with a line that begins "TL;DR:". ${REWRITE}`, "content"),
  sources: () => say("There is no list of sources at the end", `Add a heading called "Sources" with the links you used. ${REWRITE}`, "content"),
  faqs: (c) => say(c ? `Not enough questions and answers: ${c[0]}, ${c[1]} needed` : "Not enough questions and answers", "Press Rewrite to add them.", null),
  stale_year: () => say("It talks about a past year as if it were now", "Update or remove the old year in the title and text.", "content"),
  summary: (c) =>
    say(
      !c ? "The short summary is missing or too long" : c[0] === "0" ? "The short summary is missing" : `The short summary is too long: ${c[0]} characters, ${c[1]} at most`,
      "Write one or two sentences in Search preview, under Summary.",
      "seo",
    ),
  internal_links: (c) => say(c ? `Not enough links to your other pages: ${c[0]}, ${c[1]} needed` : "Not enough links to your other pages", `Link to pages on your site. ${REWRITE}`, "content"),
  external_links: (c) => say(c ? `Not enough links to outside sources: ${c[0]}, ${c[1]} needed` : "No link to an outside source", `Link to the page where a fact comes from. ${REWRITE}`, "content"),
  keyword_usage: (c) =>
    say("Some of your extra keywords are not used enough", `${c ? `Times used: ${c[0]}. Times needed: ${c[1]}. ` : ""}Use them in the text, or press Rewrite.`, "content"),
};

const SCORE_NAMES: Record<string, string> = {
  accuracy: "facts",
  depth: "detail",
  seo: "search readiness",
  voice: "writing voice",
  originality: "originality",
  citability: "easy to quote",
};
const scoreName = (k: string) => SCORE_NAMES[k] || k;
const BETTER = "Press Rewrite, or improve the text yourself.";

/** Two of the engine's checks look for this; the owner reads it once. */
const NOTHING_OWN = ["Nothing here comes from your own business", "Add one real detail: your price, a customer situation, or how you do the work."] as const;

const RULES: Rule[] = [
  [/^the article has no content yet/, () => say("The article has no text yet", "Write it first.", "content")],
  [/^freshness: dateModified is set but no substantive content change backs it/, () =>
    say("The page shows a new update date without a real change", "Make a real improvement to the text before showing it as updated.", "content")],
  [/^disclosure: this (.+?) page needs/, (m) =>
    say(`This ${m[1]} page does not say who pays or who owns the products`, "Add one sentence near the top saying if you earn money from, or own, anything listed.", "content")],
  [/^programmatic: .*needs >= (\d+) characters/, (m) =>
    say("This location page has nothing of its own", `It needs facts only this page has (${m[1]} characters or more). This cannot be added on this screen.`, null)],
  [/^ymyl: this is a (.+?) topic; record a named expert/, (m) =>
    say(`This is a ${m[1]} topic, so a qualified person must check it`, "Ask them to read it. Approve it only after they have.", null)],
  [/^ymyl: add a plain 'not (.+?) advice/, (m) =>
    say("A safety note is missing", `Add: this is not ${m[1]} advice, ask a qualified professional.`, "content")],
  [/^near-duplicate of article #(\d+) '(.*)' \((\d+)% of its phrasing is shared\)$/, (m) =>
    say(`Too similar to another article: "${m[2]}" (number ${m[1]}, ${m[3]}% the same)`, "Rewrite this one with a different angle, or delete it.", "content")],
  [/^overlaps article #(\d+) '(.*)' \((\d+)% shared phrasing\)/, (m) =>
    say(`Partly the same as "${m[2]}" (number ${m[1]}, ${m[3]}% the same)`, "Check that both are worth having.", "content")],
  [/^(\d+) numeric\/date claim\(s\) could not be fact-checked/, (m) =>
    say(`Numbers and dates not checked: ${m[1]}`, "No research is saved for this article, so check them yourself.", "content")],
  [/^(\d+) claim\(s\) not supported by the research on file: (.*)$/, (m) =>
    say(`Numbers or dates the research does not back up: ${m[2]}`, "Correct or remove them in the text.", "content")],
  [/^citations: (\d+) source\(s\) only open a home page: (.*)$/, (m) =>
    say(`Sources nobody can check: ${m[2]}`, "These links only open a home page, so the AI may have made the sources up. Press Rewrite, or put in the exact page yourself.", "content")],
  [/^research: off/, () =>
    say("The writer had no sources to use", "Web search is not connected. Add a Tavily key on the AI & engine page (see Guides), then press Rewrite.", null)],
  [/^research: paused/, () =>
    say("The writer had no sources to use", "This month's web searches are used up. Rewrite it next month, or raise the limit.", null)],
  [/^research: (failed|none)/, () =>
    say("No sources were found for this topic", "Press Rewrite to search again, or add links to good sources in the brief.", "brief")],
  [/^missing pages: not found on the site, so not linked: (.*)$/, (m) =>
    say(`Pages from your brief that do not open: ${m[1]}`, "They are not linked. Check the addresses. If visitors use a different address than WordPress, enter it in the site's WordPress settings, then press Rewrite.", null)],
  [/^copied: (\d+)% of the phrasing comes from '(.*)'$/, (m) =>
    say(`${m[1]}% of the wording comes from "${m[2]}"`, "Say it in your own words, or press Rewrite.", "content")],
  [/^review: the text changed after it was judged/, () =>
    say("The text changed after it was reviewed", "The scores belong to the older text. Have it reviewed again.", null)],
  [/^review: nobody has judged this text yet/, () => say("This text has not been reviewed yet", "It needs a review before you decide.", null)],
  [/^review: still under the mark after (\d+) rounds/, (m) =>
    say(`Still below the mark after ${m[1]} rounds of changes`, "Read it yourself and decide: approve it, rewrite it, or delete it.", null)],
  [/^style: (.*)$/, (m) => say("Parts of it read as if a machine wrote them", `Found: ${m[1]}. Press Rewrite, or correct them in the text.`, "content")],
  [/^eval gate: overall (\d+) < (\d+)/, (m) =>
    say(`Quality score is ${m[1]} out of 100, ${m[2]} or more is needed`, BETTER, "content")],
  [/^eval gate: missing sub-score: (\w+)/, (m) =>
    say(`Part of the quality check is missing: ${scoreName(m[1])}`, "Press Rewrite to check it again.", null)],
  [/^eval gate: sub-score (\w+)=([\d.]+) < floor (\d+)/, (m) =>
    say(`Quality check, ${scoreName(m[1])}: ${m[2]} out of 100, ${m[3]} or more is needed`, BETTER, "content")],
  [/^eval gate: (\d+) guidance item\(s\) lack/, () => say("The quality check gave unclear advice", "Press Rewrite to check it again.", null)],
  [/^no evaluator sub-scores were recorded/, () => say("This article did not get its quality check", "Press Rewrite to check it.", null)],
  [/^overall quality ([\d.]+) is below (\d+)/, (m) =>
    say(`Quality score is ${m[1]} out of 100 (${m[2]} or more is best)`, "Improve the text if you can.", "content")],
  [/^no quality score recorded/, () => say("This article has no quality score", "Read it carefully before you approve.", null)],
  [/^(\d+) broken external link\(s\): (.*)$/, (m) => say(`Broken links (${m[1]}): ${m[2]}`, "Fix or remove them.", "content")],
  [/^(\d+) link\(s\) could not be verified/, (m) => say(`Links we could not test: ${m[1]}`, "Open them yourself to check they work.", "content")],

  [/^title_length: Title is (\d+) characters; keep it to (\d+)/, (m) =>
    say(`The title is long: ${m[1]} characters`, `Shorten it to ${m[2]} or fewer so search results show all of it.`, "seo")],
  [/^title_keyword_position: Focus keyword '(.*)' does not appear/, (m) =>
    say(`The title does not include "${m[1]}"`, "Add it near the start of the title.", "seo")],
  [/^title_keyword_position: Focus keyword '(.*)' starts at character/, (m) =>
    say(`"${m[1]}" comes late in the title`, "Move it closer to the start.", "seo")],
  [/^tldr_length: TL;DR is (\d+) words; aim for (\d+)-(\d+)/, (m) =>
    say(`The short answer at the top is ${m[1]} words`, `Make it ${m[2]} to ${m[3]} words.`, "content")],
  [/^question_headings: Only (\d+)%/, (m) =>
    say(`Few headings are questions (${m[1]}%)`, "Turn some headings into questions people ask, and answer them right below.", "content")],
  [/^comparison_table: '(.*)' compares things/, (m) => say(`"${m[1]}" compares things without a table`, "Add a table.", "content")],
  [/^faq_duplicated:/, () => say("The same questions and answers appear twice", "Remove the question section from the article text.", "content")],
  [/^attributed_numbers: Only (\d+) line\(s\).*\(want (\d+)\+\)/, (m) =>
    say(`Few numbers say where they come from (${m[1]}, ${m[2]} or more is best)`, "Name or link the source next to each number.", "content")],
  [/^source_domains: Sources cite (\d+) distinct domain\(s\); aim for (\d+)\+/, (m) =>
    say(`Sources come from only ${m[1]} website(s)`, `Use ${m[2]} or more trusted websites.`, "content")],
  [/^weak_sources: Most sources are user-generated\/social \((.*)\)/, (m) =>
    say(`Most sources are social or forum sites: ${m[1]}`, "Use official pages or research instead.", "content")],
  [/^serp gaps: the draft does not cover (\d+) of (\d+) gap\(s\) the brief named: (.*)$/, (m) =>
    say(`Topics from your brief that are missing (${m[1]} of ${m[2]}): ${m[3]}`, "Add them to the text.", "content")],
  [/^discourse:/, () => say("The brief has no real customer questions", "Add questions your customers ask to the brief.", "brief")],
  [/^voice: distinctiveness (\d+) < (\d+): (.*)$/, (m) =>
    say(`The writing sounds generic (${m[1]} out of 100, ${m[2]} or more is best)`, `Found: ${m[3]}.`, "content")],
  [/^links: (\d+) internal links found; spec caps at (\d+)/, (m) =>
    say(`Many links to your own pages: ${m[1]}`, `Keep ${m[2]} at most.`, "content")],
  [/^links: (\d+) external links found; cap is (\d+)/, (m) =>
    say(`Many links to other websites: ${m[1]}`, `Keep ${m[2]} at most.`, "content")],
  [/^links: anchor diversity: these exact-match anchors repeat more than \d+x: (.*?)( — rewrite.*)?$/, (m) =>
    say(`The same link words are used too often: ${m[1]}`, "Word some of those links differently.", "content")],

  [/^answer: the first (\d+) words do not answer the main question \('(.*)'\)/, (m) =>
    say(m[2] ? `The question "${m[2]}" is not answered at the start` : "The main question is not answered at the start", `Answer it plainly in the first ${m[1]} words.`, "content")],
  [/^unique: .*the client has supplied none/, () =>
    say(...NOTHING_OWN, "brief")],
  [/^unique: .*the draft does not use what was supplied/, () =>
    say("The article does not use the real details you gave", "Press Rewrite, or add them to the text yourself.", "brief")],
  [/^source: no source on file for (.*)$/, (m) =>
    say(`No source for these prices or facts: ${m[1]}`, "Correct or remove them in the text.", "content")],
  [/^links: not on the approved domains or cited sources: (.*)$/, (m) =>
    say(`Links to websites you have not approved: ${m[1]}`, "Open each one. Remove the links you do not trust. If they are all good sources, you can approve anyway.", "content")],
  [/^offer: this is a client site with no services/, () =>
    say("No services or products are listed for this site", "The site's services or products must be added before its posts can pass.", null)],
  [/^offer: client posts must link/, () => say("No link to a service or product you sell", "Add one link in the text.", "content")],

  [/^image: (\d+) of (\d+) image row\(s\) have no alt text/, (m) =>
    say(`Pictures without a description: ${m[1]} of ${m[2]}`, "Make those pictures again on the Images tab.", "media")],
  [/^image: (\d+) of (\d+) image row\(s\) have no recorded/, (m) =>
    say(`Pictures without a saved size: ${m[1]} of ${m[2]}`, "The page may jump while loading. Making the picture again fixes it.", "media")],
  [/^no original data:/, () =>
    say(...NOTHING_OWN, "brief")],
  [/^experience: (\d+) first-hand experience claim\(s\).*?: (.*)$/, (m) =>
    say(`It claims experience you have not given us: ${m[2]}`, "Add the real detail behind it, or remove the claim from the text.", "brief")],
  [/^code: (.*)$/, (m) => say(`A code example has a problem: ${m[1]}`, "Correct the code in the text.", "content")],
  [/^orphan page:/, () => say("No other post links to this one", "Add a link to it from a related post.", null)],
  [/^link from this article to related pages that are hard to reach: (.*)$/, (m) =>
    say(`Related posts worth linking to: ${m[1]}`, "Add links to them in the text.", "content")],
  [/^hub page: link 1\+/, () => say("This main page does not link to a service or product page", "Add one such link.", "content")],
  [/^guides link 2–3 money pages \(found (\d+)\)/, (m) =>
    say(`Links to your service or product pages: ${m[1]}`, "A guide should have 2 or 3.", "content")],
  [/^guides link 2–3 money pages — no money targets/, () =>
    say("Links to service or product pages could not be checked", "No such pages are listed for this site.", null)],
];

export function explainReason(reason: string): GateItem {
  const draft = /^draft check '(\w+)' failed( \(.*\))?$/.exec(reason);
  if (draft && DRAFT[draft[1]]) return DRAFT[draft[1]](counts(draft[2]));
  for (const [pattern, words] of RULES) {
    const m = pattern.exec(reason);
    if (m) return reason.startsWith("eval gate:") ? { ...words(m), recorded: true } : words(m);
  }
  return { title: reason, fix: "", target: null };
}

/** The list to show: one entry per distinct point, in the engine's order. */
export function explainReasons(reasons: string[]): GateItem[] {
  const seen = new Map<string, GateItem>();
  for (const reason of reasons) {
    const item = explainReason(reason);
    seen.set(`${item.title}\n${item.fix}`, item);
  }
  return [...seen.values()];
}
