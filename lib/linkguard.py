"""Phase 1 §5.6 internal-link hardening — pure helpers.

Deterministic, no-network checks and orderings used by the draft agent's
link tools:

- ``extract_links`` / ``classify_links`` — markdown link inventory
- ``check_hygiene`` — 3-8 internal links/article + anchor diversity
  (no exact-match anchor repeated more than twice)
- ``inbound_counts`` — how many other posts link to each candidate
  (orphan rescue: pages with <3 inbound links get preference)
- ``rescue_order`` — reorder candidates so needy pages come first
  while staying stable within equal inbound counts
- ``path_key`` / ``page_depths`` / ``check_depth`` — site-graph click
  depth from the homepage (pack authority-internal: every important page
  ≤3 clicks from home)
- ``check_role_links`` — role rules (hub → BOFU; guides link 2-3 money
  pages)
"""
from __future__ import annotations

import re
from collections import deque
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import urlparse

LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")


def path_key(url: str, base_url: str = "") -> str:
    """Canonical site-path key for graph lookups: returns only the path
    component after stripping host (same-site check against base_url), query
    and fragment, and trailing slash normalisation.  Returns ``""`` for
    external URLs (host differs from *base_url* or the URL cannot be parsed)
    or unusable strings."""
    if not isinstance(url, str):
        return ""
    text = url.strip()
    if not text or text.startswith(("#", "mailto:", "tel:", "javascript:")):
        return ""
    parsed = urlparse(text)
    if "://" in text or text.startswith("/"):
        # Same normalisation as the base host (lowercase, "www." dropped). Comparing the raw hostname here
        # classed every absolute link on a www-served site as external, so inbound counts undercounted.
        host = (parsed.netloc or "").lower().removeprefix("www.")
        if base_url:
            bhost = _url_host(base_url.rstrip("/")) or ""
            if bhost and host != bhost:
                return ""
        # keep path; lowercased for comparison — typical SERP URLs are lowercased
        # anyway, and this makes graph edges deterministic.
        path = (parsed.path or "/").lower()
        if len(path) > 1 and path.endswith("/"):
            path = path.rstrip("/")
        return path
    # no scheme and no leading "/" — treat as plain path (relative)
    text = text.lower().split("#", 1)[0].split("?", 1)[0]
    if not text or text == "/":
        return "/"
    if not text.startswith("/"):
        text = "/" + text
    if len(text) > 1 and text.endswith("/"):
        text = text.rstrip("/")
    return text


def _url_host(url: str) -> str:
    if url.startswith("/"):
        return ""
    parsed = urlparse(url)
    return (parsed.netloc or "").lower().removeprefix("www.")

# Roles that map onto the pack's hub / guide / money-page taxonomy.
_HUB_ROLES = ("hub", "hub-page", "pillar", "category")
_GUIDE_ROLES = ("guide", "guides", "listicle", "resource", "informational",
                "comparison")
_MONEY_ROLES = ("bofu", "money", "transactional", "landing", "service",
                "product")


def extract_links(markdown: str) -> List[Dict[str, str]]:
    """Return ``[{"text": anchor, "url": href}, ...]`` for markdown links."""
    if not markdown:
        return []
    return [
        {"text": match.group(1).strip(), "url": match.group(2).strip()}
        for match in LINK_RE.finditer(markdown)
    ]


def classify_links(
    links: Iterable[Dict[str, str]], base_url: str = ""
) -> Dict[str, List[Dict[str, str]]]:
    """Split links into ``internal`` vs ``external``.

    Internal = relative path, shares the ``base_url`` host, or (when no
    base_url given) a path-only/localhost URL that clearly isn't a
    third-party domain guess.
    """
    from lib.content_rules import own_domains
    base_host = _url_host(base_url.rstrip("/")) if base_url else ""
    own = own_domains(base_url)
    internal: List[Dict[str, str]] = []
    external: List[Dict[str, str]] = []
    for link in links:
        url = link.get("url", "")
        host = _url_host(url)
        if not host:
            internal.append(link)
        elif base_host and (host == base_host or any(host.removeprefix("www.") == d or host.endswith("." + d) for d in own)):
            internal.append(link)
        elif not base_host and url.startswith("/"):
            internal.append(link)
        else:
            external.append(link)
    return {"internal": internal, "external": external}


def check_hygiene(
    markdown: str,
    base_url: str = "",
    min_internal: int = 3,
    max_internal: int = 8,
    max_exact_anchor: int = 2,
    min_external: int = 1,
    max_external: int = 3,
    available_internal: Optional[int] = None,
) -> Dict:
    """Spec §5.6 link hygiene report.

    ``available_internal`` is how many OTHER posts the site actually has to link to. The 3-8 internal-link
    minimum used to deadlock a site with fewer than three posts (no draft could ever pass); the minimum is
    now capped at what exists (SEO-13). ``None`` keeps the fixed minimum.

    Returns a dict with ``pass`` (bool), counts, duplicate anchors and
    ``guidance`` (actionable fixes for the generator). ``pass`` enforces:
    internal count within [min_internal, max_internal], external within
    [min_external, max_external], and no exact-match anchor repeated
    more than ``max_exact_anchor`` times.
    """
    if available_internal is not None:
        min_internal = max(0, min(min_internal, int(available_internal)))
    links = extract_links(markdown or "")
    classified = classify_links(links, base_url=base_url)
    internal = classified["internal"]
    external = classified["external"]

    anchor_counts: Dict[str, int] = {}
    for link in internal + external:
        key = link["text"].lower()
        if key:
            anchor_counts[key] = anchor_counts.get(key, 0) + 1
    duplicates = {
        anchor: count
        for anchor, count in sorted(anchor_counts.items())
        if count > max_exact_anchor
    }

    problems: List[str] = []
    if len(internal) < min_internal:
        problems.append(
            f"{len(internal)} internal links found; spec requires "
            f"{min_internal}-{max_internal} per article (link every "
            "relevant existing post if the site has fewer)."
        )
    elif len(internal) > max_internal:
        problems.append(
            f"{len(internal)} internal links found; spec caps at "
            f"{max_internal} — drop the weakest ones."
        )
    if len(external) < min_external:
        problems.append(
            f"{len(external)} external links found; at least "
            f"{min_external} citation is required for E-E-A-T."
        )
    elif len(external) > max_external:
        problems.append(
            f"{len(external)} external links found; cap is {max_external}."
        )
    if duplicates:
        problems.append(
            "anchor diversity: these exact-match anchors repeat more "
            f"than {max_exact_anchor}x: "
            + ", ".join(f'"{a}" x{n}' for a, n in duplicates.items())
            + " — rewrite the repeats with varied anchor text."
        )

    return {
        "pass": not problems,
        "internal_count": len(internal),
        "external_count": len(external),
        "duplicate_anchors": duplicates,
        "guidance": problems,
    }


def inbound_counts(
    source_hrefs: Dict[str, List[str]],
    target_slugs: Iterable[str],
    self_slug: Optional[str] = None,
) -> Dict[str, int]:
    """Count inbound links per candidate slug.

    ``source_hrefs`` maps a source post's slug path (e.g. ``"/blog/x"``)
    to every outbound href found in its ``content[].markDefs[].href``.
    A target counts a hit when a *different* post's href points at exactly
    the target's path (``/blog/<slug>``), regardless of host - authors link
    with full URLs - and ignoring query, fragment and a trailing slash.
    The comparison is on the whole path, not a substring: ``/blog/ai`` is
    NOT credited by a link to ``/blog/ai-agents`` (SEO-13), which used to
    hide real orphans. ``self_slug`` links are ignored (a post never counts
    as its own inbound).
    """
    counts: Dict[str, int] = {}
    for slug in target_slugs:
        if not slug:
            continue
        bare = slug.split("/blog/")[-1].strip("/")
        needle = path_key(f"/blog/{bare}")
        total = 0
        for source, hrefs in source_hrefs.items():
            if self_slug and source.rstrip("/") == self_slug.rstrip("/"):
                continue
            for href in hrefs or []:
                if needle and path_key(href) == needle:
                    total += 1
                    break
        counts[slug] = total
    return counts


def find_orphans(pages: Iterable[str], source_hrefs: Dict[str, List[str]], *, home: str = "/") -> List[str]:
    """Pages (paths) that NO other page links to - the explicit orphan list (SEO-13).

    ``pages`` are the site's article paths (``/blog/x``); ``source_hrefs`` maps each page to every href found in
    its body. A page counts as linked when another page (never itself, never the home page's own listing
    unless the home page is in ``source_hrefs``) points at exactly that path (host, query, fragment and a
    trailing slash are ignored). Returned sorted, so the result is stable and diffable."""
    targets = {path_key(p) for p in pages if path_key(p)}
    linked: set = set()
    for source, hrefs in (source_hrefs or {}).items():
        src = path_key(source)
        for href in hrefs or []:
            key = path_key(href)
            if key and key != src:
                linked.add(key)
    home_key = path_key(home) or "/"
    return sorted(t for t in targets if t not in linked and t != home_key)


def rescue_order(
    candidates: List[Dict], inbound: Dict[str, int]
) -> List[Dict]:
    """Orphan rescue ordering (§5.6): pages with <3 inbound links first,
    ascending, then the already-ordered tail (recency) — stable sort so
    equal-inbound candidates keep their original (newest-first) order.
    """
    def key(candidate: Dict) -> int:
        slug = candidate.get("slug", "")
        count = inbound.get(slug, 0)
        return count if count < 3 else 3

    return sorted(candidates, key=key)


def page_depths(home: str = "/", edges: Dict[str, List[str]] = None,
                *, root_depth: int = 2) -> Dict[str, int]:
    """Click-depth (from the homepage) over the internal link graph.

    ``edges`` maps a normalised page-path (source) to a list of target
    normalised paths.  ``home`` is the root path (e.g. ``"/"`` or
    ``"/blog"``).  ``root_depth`` is the assigned depth of any node whose
    indegree in the graph is zero and that is not reachable from *home* via
    the given edges.  Nodes unreachable from home or roots are omitted.

    Typical use: ``page_depths("/", edges_from_posts)`` — every published
    post becomes reachable from the blog index (depth ≈ 2); the function
    then propagates depths and flags pages whose minimum-click path from
    the homepage exceeds ``max_clicks`` (default 3) using
    :func:`check_depth`.

    Returns a dict mapping every reachable page to its minimum-click depth
    from the homepage.  Pages that are not reachable from *home* (and have
    no root path) are excluded entirely.
    """
    home = path_key(home) or "/"
    edges = edges or {}
    # normalise keys and targets
    norm: Dict[str, List[str]] = {}
    for src, targets in edges.items():
        s = path_key(src) or (home if src == "/" else "/")
        norm.setdefault(s, [])
        for t in targets:
            n = path_key(t) or "/"
            if n and n != s:
                norm[s].append(n)

    # indegree count (how many sources point at each node)
    all_nodes = set(list(norm.keys()) + [t for targets in norm.values() for t in targets])
    indeg: Dict[str, int] = {n: 0 for n in all_nodes}
    for src, targets in norm.items():
        for t in targets:
            indeg[t] = indeg.get(t, 0) + 1

    depths: Dict[str, int] = {home: 0}
    # BFS from home
    frontier = deque([home])
    while frontier:
        n = frontier.popleft()
        for t in norm.get(n, []):
            if t not in depths:
                depths[t] = depths[n] + 1
                frontier.append(t)

    # assign root_depth to indegree-zero nodes not yet assigned
    roots = [n for n, d in indeg.items() if d == 0 and n != home]
    for r in roots:
        depths[r] = root_depth
    # multi-source BFS (home + roots) — enqueue roots alongside home results
    all_frontier = deque(frontier)
    for r in roots:
        if r in depths:
            all_frontier.append(r)

    # standard BFS from combined queue (FIFO ensures minimum depth first)
    while all_frontier:
        n = all_frontier.popleft()
        for t in norm.get(n, []):
            if t not in depths:
                depths[t] = depths[n] + 1
                all_frontier.append(t)
            else:
                # already assigned; if a shorter path appears, update
                if depths[n] + 1 < depths[t]:
                    depths[t] = depths[n] + 1
                    all_frontier.append(t)

    # relaxation: any node still not assigned gets the minimum depth from
    # any assigned predecessor iteratively until fixpoint
    changed = True
    while changed:
        changed = False
        for n in all_nodes:
            if n in depths:
                continue
            # check if any predecessor has a known depth
            pred_depths = [depths[p] for p in norm if n in norm[p]]
            if pred_depths:
                min_pred = min(pred_depths)
                depths[n] = min_pred + 1
                changed = True
                all_frontier.append(n)

    # any nodes still absent after relaxation are unreachable and omitted
    return depths


def check_depth(page: str, depths: Dict[str, int], max_clicks: int = 3) -> Dict:
    """Whether *page* sits within ``max_clicks`` from the homepage.

    Returns a dict with keys ``page``, ``clicks``, ``known``, ``pass``,
    and ``guidance``.

    * ``clicks`` is the depth from the homepage as reported by
      :func:`page_depths`, or ``None`` when the page is not in the depth map.
    * ``known`` is ``True`` when a depth could be determined.
    * ``pass`` is ``True`` when the depth is ``≤ max_clicks`` (or when
      depth is unknown — fail-open so a sparse graph never blocks a draft).
    * ``guidance`` lists actionable notes (e.g. how to fix a deep page).
    """
    key = path_key(page) or (page if page == "/" else "")
    clicks = depths.get(key) if key else None
    if clicks is None:
        return {
            "page": key,
            "clicks": None,
            "known": False,
            "pass": True,
            "guidance": [],
        }
    ok = clicks <= max_clicks
    guidance = [] if ok else [
        f"'{page}' sits {clicks} clicks from the homepage "
        f"(max {max_clicks}) — link it from a hub page."
    ]
    return {
        "page": key,
        "clicks": clicks,
        "known": True,
        "pass": ok,
        "guidance": guidance,
    }


def check_role_links(
    page_role: str,
    internal_links: Iterable[Dict[str, str]],
    money_targets: Iterable[str] = (),
) -> Dict:
    """Role-specific internal-link rules (pack authority-internal).

    Rules enforced:
    - ``hub`` pages must link at least one BOFU/money page (hub → BOFU
      equity flow).  If *money_targets* are supplied and none of the
      linked targets match, ``pass`` is ``False`` with guidance.
    - ``guide``/``guides``/``listicle`` pages should link 2–3 money pages.
      If *money_targets* are supplied, the count of matched links must be
      within ``[2, 3]``; otherwise ``pass`` is ``False`` with guidance.
    - ``bofu``/``money``/``transactional``/``landing``/``service``/``product``
      pages: no rule (pass with ``rule = "none"``).
    - Unknown/empty role: pass with ``rule = "unknown"`` and no guidance.

    * ``money_targets`` may be a list of normalised paths (e.g.
      ``"/blog/pricing"``) or absolute URLs — each is canonicalised with
      ``path_key`` before matching.

    Returns a dict with keys ``pass``, ``role``, ``rule``,
    ``money_links`` (how many linked targets matched a money key),
    ``money_targets`` (how many distinct money keys exist), and
    ``guidance`` (fixes when ``pass`` is ``False``).
    """
    role = (page_role or "").strip().lower()
    links = list(internal_links)

    # Canonicalise every linked target to a path key
    link_keys = {path_key(l.get("url", "")) for l in links}
    link_keys.discard("")  # drop empties

    # Canonicalise money targets the same way
    money_keys = {path_key(t) for t in money_targets}

    count = sum(1 for k in link_keys if k in money_keys) if money_keys else 0

    if not role:
        return {
            "pass": True,
            "role": role,
            "rule": "unknown",
            "money_links": count,
            "money_targets": len(money_keys) if money_keys else 0,
            "guidance": [],
        }

    if role in _HUB_ROLES:
        if money_keys and count == 0:
            return {
                "pass": False,
                "role": role,
                "rule": "hub-no-money-link",
                "money_links": count,
                "money_targets": len(money_keys),
                "guidance": [
                    "hub page: link 1+ BOFU/money page(s) (hub → BOFU equity flow)."
                ],
            }
        return {
            "pass": True,
            "role": role,
            "rule": "hub-ok",
            "money_links": count,
            "money_targets": len(money_keys),
            "guidance": [],
        }

    if role in _GUIDE_ROLES:
        if not money_keys:
            return {
                "pass": True,
                "role": role,
                "rule": "insufficient_data",
                "money_links": count,
                "money_targets": len(money_keys),
                "guidance": [
                    "guides link 2–3 money pages — no money targets were "
                    "provided, so the check is inconclusive."
                ],
            }
        if count < 2:
            return {
                "pass": False,
                "role": role,
                "rule": "guide-too-few-money-links",
                "money_links": count,
                "money_targets": len(money_keys),
                "guidance": [
                    f"guides link 2–3 money pages (found {count}) — add "
                    f"{2 - count} more."
                ],
            }
        if count > 3:
            return {
                "pass": False,
                "role": role,
                "rule": "guide-too-many-money-links",
                "money_links": count,
                "money_targets": len(money_keys),
                "guidance": [
                    f"guides link 2–3 money pages (found {count}) — cap at "
                    f"3."
                ],
            }
        return {
            "pass": True,
            "role": role,
            "rule": "guide-ok",
            "money_links": count,
            "money_targets": len(money_keys),
            "guidance": [],
        }

    if role in _MONEY_ROLES:
        return {
            "pass": True,
            "role": role,
            "rule": "none",
            "money_links": count,
            "money_targets": len(money_keys),
            "guidance": [],
        }

    # any other role falls back to unknown
    return {
        "pass": True,
        "role": role,
        "rule": "unknown",
        "money_links": count,
        "money_targets": len(money_keys),
        "guidance": [],
    }


# --- Site structure assessment for the approval gate (SEO-13) ------------------------------------------------------
def _topic_tokens(text: str) -> set:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 2}


def index_depths(pages_newest_first: List[str], *, blog_home: str = "/blog", page_size: int = 10) -> Dict[str, int]:
    """Click depth of each post when the ONLY path to it is the paginated blog index (newest first): home -> /blog
    (1) -> index page p (1 + (p-1)) -> post. Post i (0-based) sits at 2 + i // page_size."""
    page_size = max(1, int(page_size or 10))
    return {path_key(p) or p: 2 + i // page_size for i, p in enumerate(pages_newest_first)}


def assess_structure(
    page_path: str,
    content_md: str,
    siblings: Iterable[Tuple[str, str, str]],
    *,
    base_url: str = "",
    role: str = "",
    money_targets: Iterable[str] = (),
    max_clicks: int = 3,
    page_size: int = 10,
    published: bool = False,
) -> Dict:
    """Advisory internal-link structure report for one article (never blocks: a sparse graph is normal early on).

    ``siblings`` = (path, title, markdown) of the site's OTHER published posts, newest first. Computes the live
    graph (blog index pagination + every post's in-body links), then reports:
      * inbound: how many other posts link to this page (0 on a published page = orphan);
      * deep_pages: existing posts more than ``max_clicks`` from the homepage or orphaned, ranked by topic overlap
        with this draft - the ones this draft should link to (orphan/depth rescue, pack authority-internal);
      * role: the hub/guide -> money-page rule (check_role_links) when the page has a role and money targets exist.
    Returns {"inbound", "orphan", "deep_pages", "suggest", "role", "warnings"}."""
    sibs = [(path_key(p, base_url) or p, t or "", md or "") for p, t, md in siblings]
    me = path_key(page_path, base_url) or page_path
    hrefs = {p: [l["url"] for l in extract_links(md)] for p, _, md in sibs}
    draft_links = [l["url"] for l in extract_links(content_md)]
    draft_targets = {path_key(u, base_url) for u in draft_links} - {""}

    inbound = sum(1 for p, links in hrefs.items() if p != me and me in {path_key(u, base_url) for u in links})
    # live depths: pagination model, shortened by in-body links (one BFS relaxation over the post graph)
    depths = index_depths([p for p, _, _ in sibs], page_size=page_size)
    edges = {p: [path_key(u, base_url) for u in links if path_key(u, base_url)] for p, links in hrefs.items()}
    changed = True
    while changed:
        changed = False
        for src, targets in edges.items():
            d = depths.get(src)
            if d is None:
                continue
            for t in targets:
                if t in depths and d + 1 < depths[t]:
                    depths[t] = d + 1
                    changed = True
    orphans = set(find_orphans([p for p, _, _ in sibs], hrefs))
    mine = _topic_tokens(content_md[:4000])
    deep = []
    for p, title, _ in sibs:
        if p == me or p in draft_targets:
            continue
        clicks = depths.get(p)
        if p in orphans or (clicks is not None and clicks > max_clicks):
            overlap = len(mine & _topic_tokens(title))
            if overlap:
                deep.append({"path": p, "title": title, "clicks": clicks, "orphan": p in orphans,
                             "overlap": overlap})
    deep.sort(key=lambda d: (-d["overlap"], -(d["clicks"] or 0)))
    suggest = deep[:3]

    role_report = check_role_links(role, [{"url": u} for u in draft_links], money_targets) if role else None
    warnings: List[str] = []
    if published and inbound == 0:
        warnings.append("orphan page: no other post links here - add a link to it from a related post or hub")
    if suggest:
        names = "; ".join(f"'{d['title']}' ({'orphan' if d['orphan'] else str(d['clicks']) + ' clicks deep'})"
                          for d in suggest)
        warnings.append(f"link from this article to related pages that are hard to reach: {names}")
    if role_report and not role_report["pass"]:
        warnings.extend(role_report["guidance"])
    return {"inbound": inbound, "orphan": published and inbound == 0, "deep_pages": len(deep),
            "suggest": suggest, "role": role_report, "warnings": warnings}
