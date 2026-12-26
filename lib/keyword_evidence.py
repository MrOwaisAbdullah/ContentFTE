"""Where a keyword's numbers come from, and a topic score that works with or without a paid data provider.

The ledger's old priority is volume x intent / difficulty. With no provider connected every volume is 0, so every
priority was 0 and the queue order meant nothing. Here a researcher (a person, or an assistant using a browser and
free tools) saves what they SAW, with its source, and each topic gets a score out of 100 with five visible parts.

Everything lives under one key of the row's `research_snapshot`, so nothing needs a migration:

    snapshot["evidence"] = {"numbers": [...], "history": [...], "signals": {...}, "proof": [...], "sources": [...],
                            "results": {"items": [{url, title}], "country", "seen_on", "label"}, "reason": "...",
                            "by": "...", "updated_at": iso}
    snapshot["topic_score"] = {"total": 0-100, "parts": {...}, "scored_at": iso}

Rules: a number without a source is refused, a range stays a range, and an unknown is shown as unknown, never 0.
Pure functions, no I/O.
"""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from lib import serp_fit

EVIDENCE, TOPIC_SCORE = "evidence", "topic_score"
METRICS = ("volume", "difficulty", "impressions", "cpc", "trend")

# source -> (trust, label). The most trusted source on file wins; the others stay visible.
SOURCES: Dict[str, Tuple[int, str]] = {
    "dataforseo": (100, "DataForSEO"),
    "openseo": (90, "OpenSEO"),
    "search_console": (85, "Google Search Console"),
    "google_keyword_planner": (70, "Google Keyword Planner"),
    "bing_webmaster_tools": (60, "Bing Webmaster Tools"),
    "ahrefs_free": (55, "Ahrefs free tools"),
    "semrush_free": (50, "Semrush free tools"),
    "ubersuggest": (45, "Ubersuggest"),
    "google_trends": (40, "Google Trends"),
    "other": (10, "Other"),
}
# Only the engine writes these: it knows it really asked the provider.
ENGINE_SOURCES = ("dataforseo", "openseo", "search_console")
TRENDS = ("rising", "flat", "falling")

PARTS = ("demand", "win", "fit", "first_hand", "coverage")
PART_MAX = 20
WRONG_PAGE_TYPE = 4         # most points "can we win" gets when Google shows shops or tools instead of articles
UNKNOWN_POINTS = 8          # an unknown is neither good nor bad news; it must not sink or lift a topic
JUDGED_CAP = {"demand": 12, "win": 16, "fit": PART_MAX, "first_hand": PART_MAX}
MAX_NUMBERS, MAX_HISTORY, MAX_PROOF = 24, 24, 12

_AMOUNT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?")
_RANGE = re.compile(r"^\s*(?P<a>[\d.,]+\s*[kKmM]?)\s*(?:-|–|—|\bto\b)\s*(?P<b>[\d.,]+\s*[kKmM]?)\s*\+?\s*$")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def as_dict(snapshot: Any) -> Dict[str, Any]:
    """The ledger stores a dict; old imports left a plain string or a list. All become a dict, nothing is lost."""
    if isinstance(snapshot, dict):
        return dict(snapshot)
    if isinstance(snapshot, str) and snapshot.strip():
        return {"notes": snapshot}
    if isinstance(snapshot, list) and snapshot:
        return {"items": snapshot}
    return {}


def evidence_of(snapshot: Any) -> Dict[str, Any]:
    ev = as_dict(snapshot).get(EVIDENCE)
    return dict(ev) if isinstance(ev, dict) else {}


def is_ranked(snapshot: Any) -> bool:
    """True when the row's place in the queue comes from research or from the owner, not from the old formula."""
    snap = snapshot if isinstance(snapshot, dict) else {}
    return bool(snap.get("pinned") or isinstance(snap.get(TOPIC_SCORE), dict))


def keep(old: Any, new: Any) -> Any:
    """A new snapshot from the research stage must not erase the evidence somebody saved on the row."""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return new
    return {**{k: old[k] for k in (EVIDENCE, TOPIC_SCORE, "pinned") if k in old}, **new}


def for_writer(snapshot: Any) -> Any:
    """The snapshot without keyword numbers, scores and saved sources: those choose the topic, they are not facts for
    the post. Left in, "volume 1,000" would let the fact-check accept any "1,000" the writer made up."""
    if not isinstance(snapshot, dict):
        return snapshot
    return {k: v for k, v in snapshot.items() if k not in (EVIDENCE, TOPIC_SCORE, "pinned")}


def writer_text(snapshot: Any) -> str:
    """The research a post may rely on, as text for the fact-check; "" when there is none."""
    kept = for_writer(snapshot)
    if not kept:
        return ""
    return kept if isinstance(kept, str) else json.dumps(kept, ensure_ascii=False, default=str)


def _amount(text: str) -> Optional[float]:
    m = _AMOUNT.search(text or "")
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    return value * {"k": 1_000, "m": 1_000_000}.get((m.group(2) or "").lower(), 1)


def parse_amount(raw: Any) -> Optional[Tuple[float, float]]:
    """40, "1,900", "1.2K", "100 - 1K", "100 to 1,000", {"low": 100, "high": 1000} -> (low, high); else None."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return (float(raw), float(raw)) if math.isfinite(raw) and raw >= 0 else None
    if isinstance(raw, dict):
        low, high = parse_amount(raw.get("low")), parse_amount(raw.get("high"))
        return (min(low[0], high[1]), max(low[0], high[1])) if low and high else None
    text = str(raw).strip()
    if text.startswith("-"):
        return None
    m = _RANGE.match(text)
    if m:
        a, b = _amount(m.group("a")), _amount(m.group("b"))
        return (min(a, b), max(a, b)) if a is not None and b is not None else None
    if not re.match(r"^\s*(?:[<>~≈]\s*)?[\d.,]+\s*[kKmM]?\s*\+?\s*$", text):
        return None
    value = _amount(text)
    return (value, value) if value is not None else None


def middle(low: float, high: float) -> float:
    """One figure for a range. Tools use ranges that grow by powers of ten, so the geometric middle is the fair one."""
    if high <= 0:
        return 0.0
    return high if low == high else math.sqrt(max(low, 1.0) * high)


def _today() -> date:
    return datetime.now(timezone.utc).date()


def clean_number(raw: Any, *, by_engine: bool = False) -> Tuple[Optional[Dict[str, Any]], str]:
    """(record, "") or (None, why it was refused)."""
    if not isinstance(raw, dict):
        return None, "each number must be an object with metric, value and source"
    metric = str(raw.get("metric") or "").strip().lower()
    if metric not in METRICS:
        return None, f"metric must be one of {', '.join(METRICS)}"
    source = re.sub(r"[^a-z0-9]+", "_", str(raw.get("source") or "").strip().lower()).strip("_")
    if not source:
        return None, f"{metric}: say which tool showed this number (source). A number without a source is not saved"
    label = SOURCES.get(source, ("", ""))[1]
    if source not in SOURCES:
        source, label = "other", str(raw.get("source")).strip()[:80]
    elif source == "other":
        label = str(raw.get("source_name") or "").strip()[:80]
        if not label:
            return None, f"{metric}: name the tool in source_name"
    if source in ENGINE_SOURCES and not by_engine:
        return None, (f"{metric}: {label} numbers are fetched by ContentFTE itself; save a number you read elsewhere "
                      "under the tool you read it in")
    url = str(raw.get("url") or "").strip()[:500]
    if not by_engine and not re.match(r"^https?://[^\s]+$", url):
        return None, f"{metric}: add the http(s) address of the page where you saw it (url)"
    country = str(raw.get("country") or "").strip()[:60]
    if metric in ("volume", "difficulty") and not country:
        return None, f"{metric}: say which country it is for (country), or 'global'"
    seen = str(raw.get("seen_on") or "").strip()[:10] or _today().isoformat()
    try:
        seen_date = date.fromisoformat(seen)
    except ValueError:
        return None, f"{metric}: seen_on must be a date such as {_today().isoformat()}"
    if seen_date > _today() + timedelta(days=1):            # one day of slack for time zones
        return None, f"{metric}: seen_on is in the future"
    rec: Dict[str, Any] = {"metric": metric, "source": source, "label": label, "seen_on": seen_date.isoformat()}
    if country:
        rec["country"] = country
    if url:
        rec["url"] = url
    if metric == "trend":
        value = str(raw.get("value") or "").strip().lower()
        if value not in TRENDS:
            return None, f"trend must be one of {', '.join(TRENDS)}"
        rec["value"] = value
    else:
        span = parse_amount(raw.get("value") if raw.get("value") not in (None, "")
                            else {"low": raw.get("low"), "high": raw.get("high")})
        if span is None:
            return None, f"{metric}: value must be a number or a range such as '100 - 1K'"
        if metric == "difficulty" and span[1] > 100:
            return None, "difficulty must be between 0 and 100"
        rec.update(low=span[0], high=span[1], exact=span[0] == span[1])
    note = str(raw.get("note") or "").strip()[:200]
    if note:
        rec["note"] = note
    return rec, ""


def merge_numbers(old: Iterable[dict], new: Iterable[dict]) -> Tuple[List[dict], List[dict]]:
    """(current, replaced). A newer figure from the same tool for the same country replaces the older one."""
    def key(n: dict) -> tuple:
        return (n.get("metric"), n.get("source"), str(n.get("label") or "").lower(), str(n.get("country") or "").lower())
    current = {key(n): n for n in old or [] if isinstance(n, dict)}
    replaced = []
    for n in new or []:
        prev = current.get(key(n))
        if prev is not None and str(prev.get("seen_on")) > str(n.get("seen_on")):
            replaced.append(n)
            continue
        if prev is not None and prev != n:
            replaced.append(prev)
        current[key(n)] = n
    return list(current.values())[-MAX_NUMBERS:], replaced


def best_number(numbers: Iterable[dict], metric: str) -> Optional[dict]:
    """The figure to use: most trusted source first, then the newest."""
    rows = [n for n in numbers or [] if isinstance(n, dict) and n.get("metric") == metric]
    return max(rows, key=lambda n: (SOURCES.get(str(n.get("source")), (0, ""))[0], str(n.get("seen_on") or "")),
               default=None)


def figure(number: Optional[dict]) -> Optional[float]:
    if not isinstance(number, dict) or number.get("high") is None:
        return None
    return middle(float(number.get("low") or 0), float(number["high"]))


def _plain(value: float) -> str:
    return f"{int(value):,}" if float(value).is_integer() else f"{value:,.2f}"


def describe(number: Optional[dict]) -> str:
    """'100 to 1,000 (Google Keyword Planner, PK, 2026-12-25)', or 'unknown'."""
    if not isinstance(number, dict):
        return "unknown"
    if number.get("metric") == "trend":
        text = str(number.get("value"))
    else:
        low, high = float(number.get("low") or 0), float(number.get("high") or 0)
        text = _plain(high) if low == high else f"{_plain(low)} to {_plain(high)}"
    where = ", ".join(str(p) for p in (number.get("label"), number.get("country"), number.get("seen_on")) if p)
    return f"{text} ({where})"


def clean_signals(raw: Any) -> Tuple[Dict[str, dict], List[str]]:
    """The researcher's own judgment, 0-20 per part, each with a reason. -> (accepted, problems)"""
    out: Dict[str, dict] = {}
    problems: List[str] = []
    for part, val in (raw.items() if isinstance(raw, dict) else ()):
        if part not in JUDGED_CAP:
            problems.append(f"'{part}' is not a part you score (use {', '.join(JUDGED_CAP)}; coverage is checked by code)")
            continue
        val = val if isinstance(val, dict) else {}
        reason = str(val.get("reason") or "").strip()
        try:
            points = float(val.get("points"))
        except (TypeError, ValueError):
            problems.append(f"{part}: points must be a number from 0 to {PART_MAX}")
            continue
        if not 0 <= points <= PART_MAX:
            problems.append(f"{part}: points must be from 0 to {PART_MAX}")
        elif len(reason) < 15:
            problems.append(f"{part}: give the reason (what you saw that supports the points)")
        else:
            out[part] = {"points": int(round(points)), "reason": reason[:400]}
    return out, problems


def results_of(snapshot_or_evidence: Any) -> List[dict]:
    """Google's first page as somebody saved it for this topic."""
    data = snapshot_or_evidence if isinstance(snapshot_or_evidence, dict) else {}
    ev = data.get(EVIDENCE) if isinstance(data.get(EVIDENCE), dict) else data
    saved = ev.get("results") if isinstance(ev.get("results"), dict) else {}
    return [r for r in saved.get("items") or [] if isinstance(r, dict)]


def from_provider(data: Dict[str, Any], country: str) -> Tuple[List[dict], List[dict]]:
    """(numbers, Google's first page) out of lib/seo_provider data. What the provider did not know stays unknown."""
    source, unknown = str(data.get("provider") or ""), data.get("unknown") or []
    if source not in ENGINE_SOURCES or data.get("sandbox"):
        return [], []                       # sandbox figures are made up by the provider for testing
    numbers = []
    for metric in ("volume", "difficulty"):
        if metric in unknown or data.get(metric) is None:
            continue
        rec, _ = clean_number({"metric": metric, "value": data[metric], "source": source, "country": country}, by_engine=True)
        if rec:
            numbers.append(rec)
    return numbers, serp_fit.clean_results(data.get("serp"))


def topic_score(evidence: Dict[str, Any], overlap: Optional[Dict[str, Any]] = None,
                shared: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Five parts of 20. `basis` says how each was reached: number | judged | checked | unknown.
    `overlap`: the closest own page or topic by words. `shared`: the topic whose Google results are the most alike."""
    numbers = evidence.get("numbers") or []
    signals = evidence.get("signals") if isinstance(evidence.get("signals"), dict) else {}
    parts: Dict[str, dict] = {}

    def judged(part: str) -> dict:
        sig = signals.get(part)
        if not isinstance(sig, dict):
            return {"points": UNKNOWN_POINTS, "basis": "unknown", "reason": "unknown: nobody has checked this yet"}
        cap = JUDGED_CAP[part]
        capped = min(int(sig["points"]), cap)
        note = " (capped: no number on file)" if capped < int(sig["points"]) else ""
        return {"points": capped, "basis": "judged", "reason": f"{sig['reason']}{note}"}

    volume, impressions = best_number(numbers, "volume"), best_number(numbers, "impressions")
    trend = best_number(numbers, "trend")
    if volume is not None:
        parts["demand"] = {"points": min(PART_MAX, round(5 * math.log10(1 + (figure(volume) or 0)))), "basis": "number",
                           "reason": f"searches a month: {describe(volume)}"}
    elif impressions is not None:
        parts["demand"] = {"points": min(16, round(5 * math.log10(1 + (figure(impressions) or 0)))), "basis": "number",
                           "reason": f"your pages were shown for it: {describe(impressions)}"}
    else:
        parts["demand"] = judged("demand")
    if trend is not None and parts["demand"]["basis"] != "unknown":
        step = {"rising": 2, "falling": -3}.get(str(trend.get("value")), 0)
        parts["demand"]["points"] = max(0, min(PART_MAX, parts["demand"]["points"] + step))
        parts["demand"]["reason"] += f"; interest is {describe(trend)}"

    difficulty = best_number(numbers, "difficulty")
    if difficulty is not None:
        parts["win"] = {"points": max(0, round(PART_MAX * (1 - (figure(difficulty) or 0) / 100))), "basis": "number",
                        "reason": f"difficulty: {describe(difficulty)}"}
    else:
        parts["win"] = judged("win")
    page = serp_fit.fit(results_of(evidence))
    if page["verdict"] == "mismatch":
        parts["win"] = {"points": min(parts["win"]["points"], WRONG_PAGE_TYPE), "basis": "checked", "reason": page["reason"]}
    elif page["verdict"] != "unknown":
        parts["win"]["reason"] += f"; {page['reason']}"
    parts["fit"], parts["first_hand"] = judged("fit"), judged("first_hand")

    ratio = float((overlap or {}).get("overlap_ratio") or 0)
    other = str((overlap or {}).get("with_keyword") or "")
    if overlap is None:
        parts["coverage"] = {"points": UNKNOWN_POINTS, "basis": "unknown", "reason": "not compared with your pages yet"}
    elif ratio >= 0.85:
        parts["coverage"] = {"points": 0, "basis": "checked", "reason": f"you already cover this: '{other}'"}
    elif ratio >= 0.6:
        parts["coverage"] = {"points": 8, "basis": "checked", "reason": f"close to '{other}'; needs a different angle"}
    else:
        parts["coverage"] = {"points": PART_MAX, "basis": "checked", "reason": "no page or queued topic covers this"}
    if shared and shared.get("relation") == "same page":
        parts["coverage"] = {"points": min(parts["coverage"]["points"], 2), "basis": "checked",
                             "reason": f"Google shows {shared['shared']} of the same pages for '{shared['keyword']}': one post "
                                       "should answer both"}
    elif shared:
        parts["coverage"]["reason"] += f"; related to '{shared['keyword']}' ({shared['shared']} shared results), so link the two"
    return {"total": int(sum(p["points"] for p in parts.values())), "parts": parts, "page_type": page["verdict"],
            **({"related_to": shared} if shared else {}), "scored_at": now_iso()}


def summary(snapshot: Any) -> Dict[str, Any]:
    """What a list shows for one topic: the figures in words, the score, and what is still unknown."""
    snap = as_dict(snapshot)
    ev = evidence_of(snap)
    numbers = ev.get("numbers") or []
    score = snap.get(TOPIC_SCORE) if isinstance(snap.get(TOPIC_SCORE), dict) else None
    return {
        "volume": describe(best_number(numbers, "volume")),
        "difficulty": describe(best_number(numbers, "difficulty")),
        "trend": describe(best_number(numbers, "trend")),
        "impressions": describe(best_number(numbers, "impressions")),
        "reason": str(ev.get("reason") or ""),
        "by": str(ev.get("by") or ""),
        "proof": ev.get("proof") or [],
        "page_type": serp_fit.fit(results_of(ev)),
        "score": score,
        "unknown": [p for p, v in ((score or {}).get("parts") or {}).items() if v.get("basis") == "unknown"],
    }
