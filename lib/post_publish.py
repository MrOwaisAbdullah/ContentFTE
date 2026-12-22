"""After publishing (from Search Console) and the monthly report. Pure decision functions plus one injectable query.

  * LASTING posts are not judged for 4 weeks; NEWS posts are reviewed after 2 weeks.
  * Position 8 to 20 with impressions: improve the content.
  * Position 1 to 10 with almost no clicks: rewrite title and description.
  * Two pages competing for one query: merge and redirect.
  * Monthly report: clicks, enquiries and WhatsApp taps first; impressions last.
Recommendations only: nothing is rewritten, merged or redirected automatically.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from lib.content_rules import LASTING, NEWS

WAIT_DAYS = {LASTING: 28, NEWS: 14}
MIN_IMPRESSIONS = 20
ALMOST_NO_CLICKS_CTR = 0.01
IMPROVE, RETITLE, MERGE, CHECK_PRODUCT = "improve_content", "rewrite_title_description", "merge_and_redirect", \
    "update_if_product_changed"


def review_page(*, topic_type: str, age_days: int, clicks: float, impressions: float, position: float) -> Dict:
    wait = WAIT_DAYS.get(topic_type, WAIT_DAYS[LASTING])
    if age_days < wait:
        return {"status": "waiting", "days_left": wait - age_days, "actions": []}
    actions: List[str] = []
    if impressions >= MIN_IMPRESSIONS:
        ctr = clicks / impressions if impressions else 0.0
        if 1 <= position <= 10 and ctr < ALMOST_NO_CLICKS_CTR:
            actions.append(RETITLE)
        # 8-20 asks for better content; a page 8-10 with no clicks gets both.
        if 8 <= position <= 20:
            actions.append(IMPROVE)
    if topic_type == NEWS:
        actions.append(CHECK_PRODUCT)
    return {"status": "reviewed", "actions": actions}


def competing(rows: Iterable[Dict[str, Any]], min_impressions: int = MIN_IMPRESSIONS) -> List[Dict[str, Any]]:
    """rows: Search Console rows with keys [page, query]. A query where two or more pages each get real impressions."""
    by_query: Dict[str, Dict[str, float]] = {}
    for row in rows or []:
        page, query = row["keys"][0].split("#")[0], row["keys"][1]
        pages = by_query.setdefault(query, {})
        pages[page] = pages.get(page, 0) + row.get("impressions", 0)
    out = []
    for query, pages in by_query.items():
        strong = sorted((p for p, n in pages.items() if n >= min_impressions), key=lambda p: -pages[p])
        if len(strong) >= 2:
            out.append({"query": query, "pages": strong, "action": MERGE})
    return out


def page_totals(rows: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, float]]:
    """rows keyed [page]: {page: {clicks, impressions, position}}."""
    return {r["keys"][0]: {"clicks": r.get("clicks", 0), "impressions": r.get("impressions", 0),
                           "position": r.get("position", 0.0)} for r in rows or []}


def monthly_report(*, site: str, current: Optional[Dict[str, float]], previous: Optional[Dict[str, float]],
                   enquiries: Optional[int] = None, whatsapp_taps: Optional[int] = None) -> str:
    """Plain-text report in the operator's order. A number nobody supplied says so; it is never filled in."""
    def line(label: str, value, before=None) -> str:
        if value is None:
            return f"{label}: not tracked"
        change = "" if before is None else f" (previous 28 days: {before:g})"
        return f"{label}: {value:g}{change}"
    cur, prev = current or {}, previous or {}
    return "\n".join([
        f"Monthly report: {site} (last 28 days)",
        line("Clicks", cur.get("clicks"), prev.get("clicks")),
        line("Enquiries", enquiries),
        line("WhatsApp taps", whatsapp_taps),
        line("Impressions", cur.get("impressions"), prev.get("impressions")),
    ])
