"""Which site a Discord event is about (plan TEN-05).

One bot token can only hold one gateway session, so one bot process serves every tenant's server. It used to
treat every channel as the same site: one spreadsheet, one keyword queue, one Search Console property, and
`/run` dispatched the pipeline for the instance's site no matter which server asked.

Routes are configured with DISCORD_SITE_ROUTES, a JSON object keyed by a CHANNEL id or a GUILD (server) id:

    {"111111111111111111": {"site": "acme", "spreadsheet": "Acme Content", "keywords_spreadsheet": "Acme Keywords",
                            "search_console_site_url": "sc-domain:acme.com", "approval_channel_id": 1111}}

Resolution: the channel's own route, else its guild's, else the instance default (the env values the bot always
used). A route only overrides the fields it names. Pure module (no discord import) so it is unit-testable.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Dict, Iterable, Optional

FIELDS = ("site", "spreadsheet", "keywords_spreadsheet", "search_console_site_url", "approval_channel_id")


@dataclass(frozen=True)
class Route:
    site: str = ""                                   # "" = the instance's own site
    spreadsheet: str = "ContentSpark"
    keywords_spreadsheet: str = "ContentSpark_Keywords"
    search_console_site_url: str = "https://owaisabdullah.dev/"
    approval_channel_id: Optional[int] = None


def parse_routes(raw: Optional[str], default: Route) -> Dict[int, Route]:
    """DISCORD_SITE_ROUTES text -> {id: Route}. Malformed JSON or entries are ignored (logged by the caller),
    never half-applied: a route is either fully valid or absent."""
    if not (raw or "").strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    out: Dict[int, Route] = {}
    for key, cfg in data.items():
        if not str(key).strip().isdigit() or not isinstance(cfg, dict):
            continue
        kw = {}
        for f in FIELDS:
            v = cfg.get(f)
            if v in (None, ""):
                continue
            if f == "approval_channel_id":
                if not str(v).strip().isdigit():
                    continue
                v = int(v)
            else:
                v = str(v).strip()
            kw[f] = v
        out[int(key)] = replace(default, **kw)
    return out


def resolve(channel_id: Optional[int], guild_id: Optional[int], routes: Dict[int, Route], default: Route) -> Route:
    for key in (channel_id, guild_id):
        if key is not None and key in routes:
            return routes[key]
    return default


def approval_channels(base_ids: Iterable[int], routes: Dict[int, Route]) -> list[int]:
    """The env approval channels plus every route's own approval channel, de-duplicated, order kept."""
    seen: list[int] = []
    for cid in list(base_ids) + [r.approval_channel_id for r in routes.values() if r.approval_channel_id]:
        if cid not in seen:
            seen.append(cid)
    return seen


def workflow_inputs(stage: str, route: Route, extra: Optional[dict] = None) -> dict:
    """pipeline.yml workflow_dispatch inputs: the stage, the routed site (when not the instance's own), extras."""
    inputs = {"stage": stage}
    if route.site:
        inputs["site"] = route.site
    if extra:
        inputs.update(extra)
    return inputs
