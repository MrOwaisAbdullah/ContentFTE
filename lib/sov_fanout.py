"""SEO-18: automated multi-sample share-of-voice fan-out against AI answer engines.

Each prompt is asked `samples` times on every configured engine (answers vary run to run, so one sample per prompt
is noise); a run counts as a citation when one of the answer's SOURCES is on the site's host, or the answer text
names the brand. The other domains the engine cited are the competitors for that run.

Engines (each needs only its own key; a missing key just leaves that engine out):
  perplexity  - Perplexity Sonar (PERPLEXITY_API_KEY), sources from `search_results[].url`
  gemini      - Gemini with the Google Search grounding tool (GEMINI_API_KEY), sources from
                `groundingMetadata.groundingChunks[].web` (the `title` carries the source's domain; the `uri` is
                a Google redirect)
SOV_ENGINES=perplexity,gemini narrows the set. Pure helpers (citation matching, response parsing, the fan-out
loop over injectable engines) carry no I/O so they are testable offline.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

import requests

from lib import ai_provider

logger = logging.getLogger(__name__)

Engine = Callable[[str], Dict[str, Any]]   # prompt -> {"answer": str, "sources": [{"url", "domain"}]}

PERPLEXITY_URL = "https://api.perplexity.ai/v1/sonar"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _host(value: str) -> str:
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    host = urlparse(raw if "://" in raw else f"https://{raw}").netloc or raw
    return host.split("@")[-1].split(":")[0].removeprefix("www.")


def _on_host(domain: str, brand_hosts: Iterable[str]) -> bool:
    d = _host(domain)
    return bool(d) and any(d == h or d.endswith("." + h) for h in brand_hosts if h)


def parse_perplexity(payload: Dict[str, Any]) -> Dict[str, Any]:
    answer = ""
    for choice in payload.get("choices") or []:
        answer = str(((choice or {}).get("message") or {}).get("content") or "")
        if answer:
            break
    sources = [{"url": r.get("url"), "domain": _host(r.get("url") or "")}
               for r in payload.get("search_results") or [] if isinstance(r, dict) and r.get("url")]
    if not sources:  # older responses carried a bare `citations` list
        sources = [{"url": u, "domain": _host(u)} for u in payload.get("citations") or [] if isinstance(u, str)]
    return {"answer": answer, "sources": sources}


def parse_gemini(payload: Dict[str, Any]) -> Dict[str, Any]:
    cand = (payload.get("candidates") or [{}])[0] or {}
    answer = "".join(str(p.get("text") or "") for p in ((cand.get("content") or {}).get("parts") or [])
                     if isinstance(p, dict))
    sources = []
    for chunk in (cand.get("groundingMetadata") or {}).get("groundingChunks") or []:
        web = (chunk or {}).get("web") or {}
        title, uri = str(web.get("title") or ""), str(web.get("uri") or "")
        # the uri is a vertexaisearch redirect; the title is the source's domain
        domain = _host(title) if "." in title and " " not in title.strip() else _host(uri)
        if domain:
            sources.append({"url": uri, "domain": domain})
    return {"answer": answer, "sources": sources}


def perplexity_engine(prompt: str) -> Dict[str, Any]:
    r = requests.post(os.environ.get("PERPLEXITY_SONAR_URL") or PERPLEXITY_URL,
                      headers={"Authorization": f"Bearer {os.environ.get('PERPLEXITY_API_KEY', '')}"},
                      json={"model": os.environ.get("SOV_PERPLEXITY_MODEL") or "sonar",
                            "messages": [{"role": "user", "content": prompt}]},
                      timeout=60)
    r.raise_for_status()
    return parse_perplexity(r.json())


def gemini_engine(prompt: str) -> Dict[str, Any]:
    model = os.environ.get("SOV_GEMINI_MODEL") or "gemini-3.8-flash"
    r = requests.post(GEMINI_URL.format(model=model),
                      headers={"x-goog-api-key": ai_provider.gemini_api_key()},
                      json={"contents": [{"parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]},
                      timeout=60)
    r.raise_for_status()
    return parse_gemini(r.json())


_ENGINES: Dict[str, Tuple[str, Engine]] = {
    "perplexity": ("PERPLEXITY_API_KEY", perplexity_engine),
    "gemini": ("GEMINI_API_KEY", gemini_engine),
}


def available_engines() -> Dict[str, Engine]:
    wanted = [e.strip().lower() for e in (os.environ.get("SOV_ENGINES") or "perplexity,gemini").split(",")
              if e.strip()]
    def has_key(name: str, env: str) -> bool:
        if name == "gemini":                 # the current site's own Gemini key counts (lib/ai_provider.py)
            return bool(ai_provider.gemini_api_key())
        return bool((os.environ.get(env) or "").strip())

    return {name: fn for name, (key, fn) in _ENGINES.items() if name in wanted and has_key(name, key)}


def judge(answer: Dict[str, Any], brand_hosts: Iterable[str], brand_names: Iterable[str] = ()) -> Dict[str, Any]:
    """{cited, position, competitors} for one answer. `position` = 1-based rank of the first source on the site
    (None when only the text named the brand); competitors = the other cited domains, in order, de-duplicated."""
    hosts = [_host(h) for h in brand_hosts if _host(h)]
    position: Optional[int] = None
    competitors: List[str] = []
    for i, src in enumerate(answer.get("sources") or [], start=1):
        dom = _host(src.get("domain") or src.get("url") or "")
        if not dom:
            continue
        if _on_host(dom, hosts):
            position = position or i
        elif dom not in competitors:
            competitors.append(dom)
    text = str(answer.get("answer") or "").lower()
    named = any(n and n.lower() in text for n in brand_names) or any(h and h in text for h in hosts)
    return {"cited": position is not None or named, "position": position, "competitors": competitors[:10]}


def fan_out(prompts: List[str], engines: Dict[str, Engine], brand_hosts: Iterable[str],
            brand_names: Iterable[str] = (), samples: int = 3, pause: float = 0.0
            ) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Ask every prompt `samples` times on every engine. Returns (results for record_share_of_voice, errors).
    A failed call is an error, never a recorded "not cited" (that would bias the share down)."""
    hosts, names = list(brand_hosts), [n for n in brand_names if n]
    results: List[Dict[str, Any]] = []
    errors: List[str] = []
    for platform, ask in engines.items():
        for prompt in prompts:
            for _ in range(max(1, int(samples))):
                try:
                    verdict = judge(ask(prompt), hosts, names)
                except Exception as exc:  # noqa: BLE001 - one engine outage must not lose the others' runs
                    errors.append(f"{platform}: {prompt[:60]}: {exc}")
                    continue
                results.append({"platform": platform, "prompt": prompt, **verdict})
                if pause:
                    time.sleep(pause)
    return results, errors
