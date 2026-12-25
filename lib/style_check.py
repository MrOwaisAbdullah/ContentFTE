"""The parts of "this reads like a machine wrote it" that code can point at, line by line.

The writing rules were only ever in the prompt, and nothing checked them: over half of the published posts still had the
em dashes the prompt forbids, and every one closed with the same section. Each finding here names the line and says what
to change, so a person, the writer model or an outside assistant can fix it without guessing.

severity: "fix"    a rule was broken; a reviewed draft cannot go to the owner with it
          "advice" a pattern worth a look; never blocks
The limits come from measuring 100 existing posts (see tests/test_style_check.py). This says nothing about who or what
wrote a text, and it is not meant to: it finds sameness and padding, which readers dislike whoever produced them.
Pure functions, no I/O.
"""
from __future__ import annotations

import re
import statistics
from typing import Any, Dict, Iterable, List, Tuple

from lib.voice_check import GENERIC_TELLS

SIGNPOSTS = ("let's dive", "let's explore", "let's take a look", "let's break", "let's look at", "here's what you need to know",
             "in this article", "in this post", "in this guide, we", "in this section", "without further ado",
             "as we've seen", "as mentioned earlier", "at its core", "the real question is", "what really matters",
             "needless to say", "it goes without saying", "that being said", "with that in mind", "in today's")
INFLATED = ("a testament to", "pivotal moment", "plays a vital role", "plays a crucial role", "plays a key role",
            "plays a pivotal role", "in the world of", "ever-changing", "transformative", "revolutionize",
            "unleash", "unlock the full potential", "harness the power", "supercharge", "paradigm shift", "treasure trove",
            "seamlessly", "effortlessly", "holistic", "a wide range of", "a myriad of", "a plethora of")
# Left over from a chat window or a model talking about itself. Never belongs in a post.
CHATBOT = ("i hope this helps", "let me know if", "would you like me to", "certainly!", "of course!", "great question",
           "as an ai language model", "as an ai model, i", "as a language model", "my knowledge cutoff", "as of my last", "here is a blog post", "here's a blog post",
           "[insert", "[your ", "lorem ipsum")
WORDY = {"in order to": "to", "due to the fact that": "because", "at this point in time": "now", "in the event that": "if",
         "has the ability to": "can", "have the ability to": "can", "it should be noted that": "(cut)",
         "for the purpose of": "for", "a large number of": "many", "in the process of": "(cut)"}
EMPTY_ENDINGS = ("the future looks bright", "exciting times", "the possibilities are endless", "a step in the right direction",
                 "the journey toward", "stay ahead of the curve", "take your business to", "in the long run, it")
# Ordinary words, but models reach for them far more often than people do. Only a cluster of them means anything.
MODEL_WORDS = re.compile(r"\b(?:additionally|furthermore|moreover|crucial(?:ly)?|pivotal|delv(?:e|es|ing)|enhanc(?:e|es|ed|ing)|"
                         r"foster(?:s|ed|ing)?|garner(?:s|ed)?|intricate|intricacies|interplay|landscape|showcas(?:e|es|ed|ing)|"
                         r"tapestry|testament|underscor(?:e|es|ed|ing)|vibrant|leverag(?:e|es|ed|ing)|streamlin(?:e|es|ed|ing)|"
                         r"robust|empower(?:s|ed|ing)?|realm|navigat(?:e|ing) the|aligns? with)\b", re.I)
COPULA = re.compile(r"\b(?:serves|stands|functions|acts) as (?:a|an|the)\b", re.I)
CLIPPED_NO = re.compile(r"[,.]\s+[Nn]o (?:\w+ ){0,2}(?:guess\w*|fluff|hassle|headaches?|surprises|friction|guesswork|jargon|strings|needed|required)\b[^.\n]{0,25}[.!]")
LABEL_ITEM = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])\s+\*\*[^*\n]{2,60}(?::\*\*|\*\*\s*[:–—-])", re.M)
# Check marks and crosses are left out: comparison tables use them.
EMOJI = re.compile("(?![\u2713\u2714\u2717\u2718])[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50]")
VAGUE = re.compile(r"\b(?:studies (?:show|suggest|have shown)|research (?:shows|suggests|indicates)|experts (?:agree|say|"
                   r"believe|recommend)|many (?:experts|people) (?:say|believe|agree)|it is widely (?:known|believed|accepted)|"
                   r"industry (?:experts|leaders|insiders)|statistics show)\b", re.I)
NOT_JUST = re.compile(r"\b(?:not|isn['’]t|aren['’]t|wasn['’]t|doesn['’]t|don['’]t)\s+(?:just|only|merely|simply)\b"
                      r"[^.?!\n]{2,110}?(?:\bbut\b|[,;—–]\s*(?:it|they|this|that|you|we)(?:['’]s|['’]re|\s+(?:is|are))\b"
                      r"|\.\s+(?:It|They|This|That)(?:['’]s|['’]re|\s+(?:is|are))\b)", re.I)
ING_TAIL = re.compile(r",\s+(?:thereby\s+|thus\s+)?(?:highlighting|underscoring|emphasi[sz]ing|ensuring|reflecting|showcasing|"
                      r"demonstrating|illustrating|reinforcing|fostering|enabling|allowing|making it|contributing to|"
                      r"signal(?:l)?ing|cementing|solidifying)\b", re.I)
DESPITE = re.compile(r"\b(?:despite|while) these (?:challenges|limitations|hurdles|obstacles)\b", re.I)
GENERIC_HEADINGS = {"introduction", "conclusion", "overview", "final thoughts", "summary", "wrapping up", "in summary",
                    "key takeaways", "background", "the bottom line"}

ING_PER_1K = 2.0             # "-ing" tails per 1,000 words before it is worth a note
FILLER_PER_1K = 2.0
MODEL_WORDS_PER_1K = 6.0
BOLD_PER_1K = 14.0
LABEL_ITEMS = 9              # bold-label list items in one post
MIN_SENTENCES = 25           # below this the rhythm figures mean nothing
MIN_VARIATION = 0.35         # spread of sentence lengths (standard deviation / mean); the middle of the 100 measured posts
SAME_OPENER_RUN = 3          # sentences in a row that start with the same word
MAX_PER_RULE = 6
RECENT = 10
SAME_SHAPE_SHARE = 0.5       # half of the recent posts already have exactly this shape

_FENCE = re.compile(r"^(```|~~~).*?^\1\s*$", re.M | re.S)
_HEAD = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$", re.M)
_MARKERS = (("tldr", re.compile(r"TL\s*;?\s*DR", re.I)), ("introduction", re.compile(r"^introduction\b", re.I)),
            ("takeaways", re.compile(r"\btakeaways?\b", re.I)), ("faq", re.compile(r"\bfaqs?\b|frequently asked", re.I)),
            ("bottom line", re.compile(r"\bbottom line\b|\bverdict\b", re.I)),
            ("conclusion", re.compile(r"\bconclusion\b|final thoughts|wrapping up", re.I)),
            ("sources", re.compile(r"^(?:sources|references)\b", re.I)))


def _blank(match: "re.Match[str]") -> str:
    return re.sub(r"[^\n]", " ", match.group(0))


def _prose(md: str) -> str:
    """Code, link addresses, block quotes, quoted speech and the Sources list blanked out, line numbers unchanged.
    What somebody else wrote is not the writer's style."""
    text = _FENCE.sub(_blank, md or "")
    text = re.sub(r"`[^`\n]*`", _blank, text)
    text = re.sub(r"(?<=\])\([^)\n]*\)", _blank, text)
    text = re.sub(r"^\s*>(?!\s*\**\s*TL).*$", _blank, text, flags=re.M | re.I)
    text = re.sub(r"“[^”\n]{0,400}”|\"[^\"\n]{0,400}\"", _blank, text)
    m = re.search(r"^##[ \t]+(?:Sources|References)\b", text, re.M | re.I)
    return text[:m.start()] if m else text


def sentences(text: str) -> List[str]:
    """Running prose only: headings, lists and tables have a rhythm of their own."""
    body = "\n".join(line if line.strip() and not re.match(r"\s*(?:#|[-*+]\s|\d+[.)]\s|\||>)", line) else "\n"
                     for line in text.split("\n"))
    out = []
    for block in re.split(r"\n\s*\n", body):
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[\"'“(]?[A-Z0-9])", " ".join(block.split())) if s.strip()]
    return [s for s in out if len(s.split()) >= 2]


def variation(text: str) -> float | None:
    lengths = [len(s.split()) for s in sentences(text)]
    if len(lengths) < MIN_SENTENCES:
        return None
    mean = statistics.fmean(lengths)
    return round(statistics.pstdev(lengths) / mean, 3) if mean else None


def shape(md: str) -> Tuple[str, ...]:
    """The fixed blocks a post uses, in order: ('tldr', 'introduction', 'bottom line', 'sources'). Two posts with the
    same shape look stamped from one template, whatever their topics are."""
    found: List[str] = []
    text = _FENCE.sub(_blank, md or "")
    if _MARKERS[0][1].search(text[:800]):
        found.append("tldr")
    for m in _HEAD.finditer(text):
        for name, pattern in _MARKERS[1:]:
            if pattern.search(m.group(2)) and name not in found:
                found.append(name)
    return tuple(found)


def shape_share(md: str, recent: Iterable[str]) -> Tuple[float, int]:
    """(share of the recent posts with exactly this shape, how many were compared)."""
    mine = shape(md)
    others = [shape(r) for r in list(recent or [])[:RECENT] if (r or "").strip()]
    return (sum(o == mine for o in others) / len(others) if others and mine else 0.0), len(others)


def _finding(rule: str, severity: str, message: str, fix: str, places: List[dict] | None = None, **extra: Any) -> dict:
    return {"rule": rule, "severity": severity, "message": message, "fix": fix, "places": (places or [])[:MAX_PER_RULE],
            "count": len(places or []) or 1, **extra}


def check(content_md: str, *, title: str = "", summary: str = "", recent: Iterable[str] = ()) -> Dict[str, Any]:
    md = content_md or ""
    text = _prose(md)
    words = max(1, len(re.findall(r"\w+", text)))
    lines = md.split("\n")
    findings: List[dict] = []

    def at(pos: int) -> dict:
        n = text.count("\n", 0, pos)
        return {"line": n + 1, "text": lines[n].strip()[:200] if n < len(lines) else ""}

    def phrase_places(phrases: Iterable[str]) -> List[dict]:
        low = text.lower().replace("’", "'")
        hits = [(m.start(), p) for p in phrases for m in re.finditer(r"(?<!\w)" + re.escape(p), low)]
        return [{**at(pos), "phrase": p} for pos, p in sorted(hits)]

    dashes = [at(m.start()) for m in re.finditer(r"—|(?<=\w) – (?=\w)|(?<=\w) -- (?=\w)", text)]
    dashes += [{"line": 0, "text": f"{name}: {val}"[:200]} for name, val in (("title", title), ("summary", summary)) if "—" in (val or "")]
    if dashes:
        findings.append(_finding("em_dash", "fix", f"{len(dashes)} em dash(es)",
                                 "Use a full stop, a comma or brackets instead.", dashes))
    posts = phrase_places(SIGNPOSTS)
    if posts:
        findings.append(_finding("signposting", "fix", "announces what comes next instead of saying it",
                                 "Delete the announcement and start with the point.", posts))
    pairs = [at(m.start()) for m in NOT_JUST.finditer(text)]
    if pairs:
        findings.append(_finding("not_just_but", "fix" if len(pairs) > 1 else "advice",
                                 f"{len(pairs)} 'not just X, but Y' construction(s)", "Say what it is. Drop the half that says what it is not.", pairs))
    vague = [at(m.start()) for m in VAGUE.finditer(text) if "](" not in at(m.start())["text"]]
    if vague:
        findings.append(_finding("vague_source", "fix", "an unnamed authority ('studies show', 'experts agree')",
                                 "Name and link the source, or remove the claim.", vague))
    filler = phrase_places(dict.fromkeys((*GENERIC_TELLS, *INFLATED)))
    if filler:
        dense = len(filler) * 1000 / words >= FILLER_PER_1K
        findings.append(_finding("filler", "fix" if dense else "advice", "stock phrases that add no information",
                                 "Replace with the plain fact, or cut.", filler))
    chat = phrase_places(CHATBOT)
    if chat:
        findings.append(_finding("chat_leftover", "fix", "text from a chat reply or an unfilled placeholder", "Delete it.", chat))
    wordy = phrase_places(WORDY)
    if wordy:
        findings.append(_finding("wordy", "fix" if len(wordy) > 2 else "advice", "long phrases for short words",
                                 "Use: " + ", ".join(f"'{p}' -> {WORDY[p]}" for p in dict.fromkeys(w["phrase"] for w in wordy)) + ".", wordy))
    endings = phrase_places(EMPTY_ENDINGS)
    if endings:
        findings.append(_finding("empty_ending", "fix", "an upbeat line that says nothing", "End on the last useful point.", endings))
    vocab = [{**at(m.start()), "phrase": m.group(0)} for m in MODEL_WORDS.finditer(text)]
    if len(vocab) * 1000 / words >= MODEL_WORDS_PER_1K and len(vocab) >= 5:
        common = ", ".join(sorted({v["phrase"].lower() for v in vocab})[:8])
        findings.append(_finding("model_vocabulary", "fix", f"{len(vocab)} words machines overuse ({common})",
                                 "Use the plain word you would say out loud.", vocab))
    copula = [at(m.start()) for m in COPULA.finditer(text)]
    if len(copula) > 1:
        findings.append(_finding("serves_as", "advice", "'serves as' and similar instead of 'is'", "Use 'is' or 'are'.", copula))
    clipped = [at(m.start()) for m in CLIPPED_NO.finditer(text)]
    if clipped:
        findings.append(_finding("clipped_no", "advice", "a clipped 'no fuss, no guesswork' line", "Write the full sentence, or cut it.", clipped))
    emoji = [at(m.start()) for m in EMOJI.finditer(text)]
    if emoji:
        findings.append(_finding("emoji", "fix", f"{len(emoji)} emoji(s)", "Remove them.", emoji))
    labels = [at(m.start()) for m in LABEL_ITEM.finditer(text)]
    if len(labels) >= LABEL_ITEMS:
        findings.append(_finding("label_lists", "advice", f"{len(labels)} list items start with a bold label",
                                 "Keep that form for true reference lists. Turn the others into sentences or plain items.", labels))
    bold = re.findall(r"\*\*[^*\n]+\*\*", text)
    if len(bold) * 1000 / words >= BOLD_PER_1K and len(bold) >= 12:
        findings.append(_finding("bold", "advice", f"{len(bold)} bold phrases", "Keep bold for the few words a scanning reader needs."))
    echo = []
    for m in _HEAD.finditer(text):
        after = re.match(r"\s*\n+([^\n#]{3,70}[.!?])[ \t]*\n\s*\n", text[m.end():])
        if after and len(after.group(1).split()) <= 7:
            echo.append(at(m.end() + after.start(1)))
    if len(echo) > 1:
        findings.append(_finding("warm_up_line", "advice", "a short warm-up line under the heading before the content starts",
                                 "Start with the content.", echo))
    tails = [at(m.start()) for m in ING_TAIL.finditer(text)]
    if len(tails) * 1000 / words >= ING_PER_1K and len(tails) > 1:
        findings.append(_finding("ing_tail", "advice", "sentences that end in ', highlighting...' or ', ensuring...'",
                                 "Cut the tail, or make it a sentence that says something new.", tails))
    wraps = [at(m.start()) for m in DESPITE.finditer(text)]
    if wraps:
        findings.append(_finding("despite_wrapup", "advice", "a 'despite these challenges' wrap-up", "Cut it.", wraps))
    generic = [{**at(m.start()), "phrase": m.group(2)} for m in _HEAD.finditer(text)
               if m.group(2).strip().strip("*_:").lower() in GENERIC_HEADINGS]
    if generic:
        findings.append(_finding("generic_heading", "fix", "a heading that could sit on any article",
                                 "Name what the section says, or remove the heading.", generic))
    spread = variation(text)
    if spread is not None and spread < MIN_VARIATION:
        findings.append(_finding("even_rhythm", "advice", f"sentences are all about the same length (spread {spread})",
                                 "Mix short sentences with longer ones. Split or join where the thought allows.", value=spread))
    runs = []
    sents = sentences(text)
    firsts = [re.sub(r"\W", "", s.split()[0]).lower() for s in sents]
    n = 0
    while n < len(firsts):
        end = n
        while end + 1 < len(firsts) and firsts[end + 1] == firsts[n]:
            end += 1
        if end - n + 1 >= SAME_OPENER_RUN and firsts[n]:
            runs.append({"line": 0, "text": f"{end - n + 1} sentences in a row start with '{sents[n].split()[0]}': {sents[n][:120]}"})
        n = end + 1
    if runs:
        findings.append(_finding("same_opener", "advice", "several sentences in a row start with the same word",
                                 "Change the order of some of them.", runs))
    recent = list(recent or [])
    share, compared = shape_share(md, recent)
    if compared >= 4 and share >= SAME_SHAPE_SHARE:
        findings.append(_finding("same_shape", "advice",
                                 f"{round(share * 100)}% of the last {compared} posts have the same blocks: {', '.join(shape(md))}",
                                 "Drop or replace one of the standard blocks, or open or close in a different way.", value=round(share, 2)))
    fixes = [f for f in findings if f["severity"] == "fix"]
    return {"pass": not fixes, "fixes": len(fixes), "findings": findings, "shape": list(shape(md)), "variation": spread}


def as_text(result: Dict[str, Any], *, only_fixes: bool = False) -> List[str]:
    """One line per finding, with the places, for a revision request or a warning list."""
    out = []
    for f in result.get("findings") or []:
        if only_fixes and f["severity"] != "fix":
            continue
        where = "; ".join((f"line {p['line']}: " if p.get("line") else "") + (f"'{p['phrase']}'" if p.get("phrase") else p["text"][:90])
                          for p in f["places"][:3])
        out.append(f"{f['rule']}: {f['message']}. {f['fix']}" + (f" ({where})" if where else ""))
    return out


def plain_title(title: str) -> str:
    """A title with an em dash reads naturally with a colon, unless it already has one."""
    first, *rest = re.split(r"\s*—\s*", (title or "").strip())
    return first + ((", " if ":" in first else ": ") + ", ".join(rest) if rest else "")


def without_em_dashes(text: str) -> str:
    """The owner's rule is "never", and models break it in about half of all drafts. After the writer has had its
    chance to rephrase, what is left becomes a comma. Code, link addresses and quoted words are left alone."""
    keep: List[str] = []

    def stash(m: "re.Match[str]") -> str:
        keep.append(m.group(0))
        return f"\x00{len(keep) - 1}\x00"
    out = _FENCE.sub(stash, text or "")
    out = re.sub(r"`[^`\n]*`|(?<=\])\([^)\n]*\)|“[^”\n]*”|\"[^\"\n]*\"", stash, out)
    out = re.sub(r"(?m)^(\s*(?:[-*+]\s+|>\s*)?)—\s*", r"\1", out)            # a line that starts with one
    out = re.sub(r"(\*\*[^*\n]+\*\*)\s*—\s*", r"\1: ", out)                  # "**Term** — meaning"
    out = re.sub(r"\s*—\s*(?=[.,;:!?)]|$)", "", out, flags=re.M)             # nothing after it
    out = re.sub(r"(?<=[.,;:!?(])\s*—\s*", " ", out)
    out = re.sub(r"\s*—\s*", ", ", out)
    return re.sub("\x00(\\d+)\x00", lambda m: keep[int(m.group(1))], out)
