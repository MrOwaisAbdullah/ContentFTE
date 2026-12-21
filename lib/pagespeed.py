"""Core Web Vitals measurement through the PageSpeed Insights API (seo-pack technical-foundations).

Google judges a page on field data (real Chrome users, 75th percentile): LCP <= 2.5 s, INP <= 200 ms, CLS <= 0.1.
`measure(url)` asks PageSpeed Insights for that field data (and the lab run as a fallback when the page has too little
traffic to have field data) and returns each metric with its verdict. Key optional: PAGESPEED_API_KEY raises the quota.
Network goes through `lib.safe_fetch`; tests inject `fetch`.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, Optional

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
# metric -> (good upper bound, poor lower bound), in the metric's own unit
THRESHOLDS = {"lcp_ms": (2500, 4000), "inp_ms": (200, 500), "cls": (0.1, 0.25)}
_FIELD = {"lcp_ms": "LARGEST_CONTENTFUL_PAINT_MS", "inp_ms": "INTERACTION_TO_NEXT_PAINT",
          "cls": "CUMULATIVE_LAYOUT_SHIFT_SCORE"}
_LAB = {"lcp_ms": "largest-contentful-paint", "cls": "cumulative-layout-shift"}


def verdict(metric: str, value: Optional[float]) -> str:
    if value is None:
        return "unknown"
    good, poor = THRESHOLDS[metric]
    return "good" if value <= good else ("poor" if value > poor else "needs-improvement")


def _default_fetch(url: str) -> Dict[str, Any]:
    from lib import safe_fetch
    resp = safe_fetch.safe_get(url, timeout=60, max_bytes=8_000_000)
    resp.raise_for_status()
    return resp.json()


def parse(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Reduce a PageSpeed response to {metrics, overall}. CLS in field data arrives multiplied by 100."""
    field = ((payload.get("loadingExperience") or {}).get("metrics")) or {}
    audits = ((payload.get("lighthouseResult") or {}).get("audits")) or {}
    metrics: Dict[str, Dict[str, Any]] = {}
    for name, fkey in _FIELD.items():
        val = (field.get(fkey) or {}).get("percentile")
        source = "field"
        if val is not None and name == "cls":
            val = float(val) / 100.0
        if val is None and name in _LAB:
            raw = (audits.get(_LAB[name]) or {}).get("numericValue")
            val, source = (float(raw) if raw is not None else None), "lab"
        metrics[name] = {"value": val, "verdict": verdict(name, val), "source": source if val is not None else None}
    known = [m["verdict"] for m in metrics.values() if m["verdict"] != "unknown"]
    overall = "unknown" if not known else ("poor" if "poor" in known else
                                          ("needs-improvement" if "needs-improvement" in known else "good"))
    return {"metrics": metrics, "overall": overall,
            "has_field_data": any(m["source"] == "field" for m in metrics.values())}


def measure(url: str, *, strategy: str = "mobile", fetch: Optional[Callable[[str], Dict[str, Any]]] = None) -> Dict:
    from urllib.parse import urlencode
    params = {"url": url, "strategy": strategy if strategy in ("mobile", "desktop") else "mobile",
              "category": "performance"}
    key = (os.environ.get("PAGESPEED_API_KEY") or "").strip()
    if key:
        params["key"] = key
    try:
        result = parse((fetch or _default_fetch)(f"{API}?{urlencode(params)}"))
    except Exception as exc:  # noqa: BLE001 - quota, timeout and blocked URLs are all "could not measure"
        return {"url": url, "strategy": params["strategy"], "ok": False, "error": type(exc).__name__}
    return {"url": url, "strategy": params["strategy"], "ok": True, **result}


def warnings_for(result: Dict[str, Any]) -> list:
    if not result.get("ok"):
        return []
    labels = {"lcp_ms": "LCP", "inp_ms": "INP", "cls": "CLS"}
    out = []
    for name, m in (result.get("metrics") or {}).items():
        if m["verdict"] in ("poor", "needs-improvement"):
            out.append(f"{labels[name]} {m['value']:.2f} is {m['verdict']} ({m['source']}) on {result['url']}")
    return out
