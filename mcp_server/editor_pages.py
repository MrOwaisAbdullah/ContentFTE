"""What the online assistant server shows a browser (the sign-in page), and the limits in front of everything it serves.

The page looks like the console's login: same colours, same card. It needs no script, no font and no picture from
anywhere, so its security policy can refuse all of them.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
from html import escape
from typing import Any, Dict
from urllib.parse import urlsplit

from mcp.server.fastmcp import FastMCP
from mcp.server.streamable_http_manager import RequestBodyLimitMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response

from lib.limits import check_rate
from mcp_server import editor_auth
from sdk import assistant_keys as store

# Requests a minute from one address. Keys and tokens are 256 random bits, so this is about load, not about guessing.
PER_MINUTE = {"/register": 10, "/authorize": 30, "/connect": 20, "/token": 60, "/revoke": 30, "/mcp": 300}
SMALL_BODY = 64 * 1024

# Hallmark · component: sign-in card · genre: the console's own · theme: console tokens (console/app/globals.css)
# states: default · hover · focus · active · error · expired (no script, so no loading state)
_CSS = """
:root{color-scheme:light dark;--page:#f4f0ea;--card:#fff;--line:rgba(0,0,0,.14);--ink:#111318;--dim:#555964;--action:#c2410c;
--action-hover:#9a3412;--on-action:#fff;--ring:#c2410c;--danger:#b3261e;--field:#f8f6f2;--space:16px}
@media (prefers-color-scheme:dark){:root{--page:#0a0c10;--card:#151822;--line:rgba(255,255,255,.18);--ink:#f4f0ea;--dim:#a9acb5;
--action:#f2643a;--action-hover:#ff8058;--on-action:#1c0a03;--ring:#ffb5a0;--danger:#f87171;--field:#0e1119}}
*{box-sizing:border-box}
html,body{margin:0;overflow-x:clip}
body{background:var(--page);color:var(--ink);font:15px/1.55 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:26rem;margin:clamp(16px,10vh,96px) auto;padding:0 var(--space)}
section{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:clamp(20px,6vw,32px)}
h1{font-size:20px;line-height:1.3;margin:0 0 8px;overflow-wrap:anywhere}
p{margin:0 0 12px;overflow-wrap:anywhere}
.dim{color:var(--dim)}.small{font-size:13px}
strong{font-weight:600}
label{display:block;font-weight:600;margin:20px 0 6px}
input{width:100%;margin-bottom:6px;min-height:44px;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:var(--field);color:var(--ink);
font:14px ui-monospace,"Cascadia Code",Consolas,monospace}
input[aria-invalid=true]{border-color:var(--danger)}
input:focus-visible,button:focus-visible{outline:2px solid var(--ring);outline-offset:2px}
.error{color:var(--danger);margin:8px 0 0}
.row{display:flex;gap:8px;margin:16px 0 0}
button{min-height:44px;padding:0 18px;border-radius:8px;border:1px solid var(--line);background:transparent;color:var(--ink);font-size:14px;font-weight:600;line-height:1;
font-family:inherit;white-space:nowrap;cursor:pointer}
button:hover{background:var(--field)}button:active{transform:translateY(1px)}
.go{flex:1;background:var(--action);border-color:var(--action);color:var(--on-action)}
.go:hover{background:var(--action-hover);border-color:var(--action-hover)}
.note{border-top:1px solid var(--line);margin:20px 0 0;padding-top:16px}
"""
_STYLE_HASH = base64.b64encode(hashlib.sha256(_CSS.encode()).digest()).decode()


def _page(title: str, body: str, status: int = 200, goes_to: str = "") -> HTMLResponse:
    """`goes_to`: the app's address. Chrome applies `form-action` to where a form ends up, so it has to be named."""
    parts = urlsplit(goes_to)
    target = f"{parts.scheme}://{parts.netloc}" if parts.scheme in ("http", "https") else f"{parts.scheme}:" if parts.scheme else ""
    if not re.match(r"^[a-z][a-z0-9+.-]*:(//[A-Za-z0-9.\-\[\]:]+)?$", target):
        target = ""
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(title)}</title><style>{_CSS}</style></head><body><main><section>{body}</section></main></body></html>")
    return HTMLResponse(html, status_code=status, headers={
        "Content-Security-Policy": f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; form-action 'self' {target}; base-uri 'none'; "
                                   "frame-ancestors 'none'",
        "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
        "X-Robots-Tag": "noindex, nofollow"})


def _where(address: str) -> str:
    parts = urlsplit(address)
    if parts.hostname in editor_auth.LOOPBACK:
        return "an app on this computer"
    return parts.hostname if parts.scheme == "https" and parts.hostname else f"the {parts.scheme} app on this computer"


def _expired() -> HTMLResponse:
    return _page("Link expired", "<h1>This sign-in link has expired</h1><p class=\"dim\">Links work once, for 15 minutes. Go back to your app and "
                                 "choose Connect again.</p>", 410)


def _form(token: str, row: Dict[str, Any], error: str = "", status: int = 200) -> HTMLResponse:
    app, where = escape(row["app"]), escape(_where(row["redirect_uri"]))
    wrong = f'<p class="error small" id="why" role="alert">{escape(error)}</p>' if error else ""
    body = f"""<h1>Connect {app} to ContentFTE</h1>
<p class="dim">It will be able to research topics, write briefs, start articles, and check, score and correct drafts. It can't approve or publish.</p>
<form method="post" action="/connect" autocomplete="off">
<input type="hidden" name="request" value="{escape(token, quote=True)}">
<label for="key">Assistant key</label>
<input id="key" name="key" type="password" required autofocus autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="200"
 aria-describedby="{'why ' if error else ''}hint"{' aria-invalid="true"' if error else ''}>
{wrong}<p class="dim small" id="hint">Make one in the console: AI &amp; engine, Connect an assistant. It starts with cfta_.</p>
<div class="row"><button class="go" type="submit">Connect</button><button type="submit" name="cancel" value="1" formnovalidate>Cancel</button></div>
</form>
<p class="note dim small">Next you go to <strong>{where}</strong>. Continue only if you started this yourself a moment ago. The app chose the name
shown above, so check that address.</p>"""
    return _page(f"Connect {row['app']}", body, status, row["redirect_uri"])


async def connect(request: Request) -> Response:
    if request.method == "GET":
        token = str(request.query_params.get("request") or "")[:200]
        row = await asyncio.to_thread(store.read_request, token)
        return _form(token, row) if row else _expired()

    form = await request.form()
    token, key = str(form.get("request") or "")[:200], str(form.get("key") or "").strip()[:200]
    if form.get("cancel"):
        row = await asyncio.to_thread(store.cancel_request, token)
        return RedirectResponse(editor_auth.back_to_app(row, error="access_denied"), 303, _NO_STORE) if row else _expired()
    done = await asyncio.to_thread(store.finish_request, token, key)
    if done:
        return RedirectResponse(editor_auth.back_to_app(done, code=done["code"]), 303, _NO_STORE)
    row = await asyncio.to_thread(store.read_request, token)
    if row is None:
        return _expired()
    why = ("This key doesn't work. It may have been revoked, or a character is missing." if store.looks_like_key(key) else
           "That isn't an assistant key. Site keys and passwords don't work here.")
    return _form(token, row, why, 401)


_NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def add(mcp: FastMCP, public_url: str) -> None:
    mcp.custom_route("/connect", methods=["GET", "POST"])(connect)

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> Response:
        # No database call: a check every 30 seconds would keep a sleeping Neon database awake all month.
        return JSONResponse({"ok": True})

    @mcp.custom_route("/", methods=["GET"])
    async def home(_: Request) -> Response:
        return PlainTextResponse(f"ContentFTE assistant server. Add this address to your app: {public_url}/mcp\n", headers={"X-Robots-Tag": "noindex"})

    @mcp.custom_route("/.well-known/oauth-protected-resource", methods=["GET"])
    async def resource(_: Request) -> Response:
        # The standard address ends in /mcp and the library serves it; some apps only ask here.
        return JSONResponse({"resource": f"{public_url}/mcp", "authorization_servers": [f"{public_url}/"], "scopes_supported": [editor_auth.SCOPE],
                             "bearer_methods_supported": ["header"]}, headers={"Access-Control-Allow-Origin": "*"})


class Guard:
    """In front of the server: a limit per address, small bodies outside /mcp, and the key accepted the ways apps send it
    (`X-Api-Key: cfta_...`, or `Authorization: cfta_...` without the word Bearer)."""

    def __init__(self, app: Any):
        self.app = app
        self.small = RequestBodyLimitMiddleware(app, SMALL_BODY)

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"].rstrip("/") or "/"
        limit = PER_MINUTE.get(path, 0)
        wait = check_rate(("assistant-address", path, (scope.get("client") or ("",))[0]), limit) if limit else 0
        if wait:
            await self._too_many(path, wait)(scope, receive, send)
            return
        if path != "/mcp":
            await self.small(scope, receive, send)
            return
        headers = [(k, v) for k, v in scope["headers"]]
        named = dict(headers)
        given = named.get(b"authorization") or named.get(b"x-api-key") or b""
        if given.startswith(store.KEY_PREFIX.encode()):
            headers = [(k, v) for k, v in headers if k != b"authorization"] + [(b"authorization", b"Bearer " + given)]
        await self.app({**scope, "path": "/mcp", "headers": headers}, receive, send)

    @staticmethod
    def _too_many(path: str, wait: int) -> Response:
        if path == "/connect":
            out: Response = _page("Too many tries", f"<h1>Too many tries</h1><p class=\"dim\">Wait {wait} seconds, then reload this page.</p>", 429)
        else:
            out = Response(json.dumps({"error": "temporarily_unavailable", "error_description": f"too many requests, wait {wait} seconds"}), 429,
                           media_type="application/json")
        out.headers["Retry-After"] = str(wait)
        return out
