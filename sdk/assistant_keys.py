"""Keys and app sign-ins for outside assistants (Claude, ChatGPT, Gemini, Grok, Muse).

An assistant key opens one door only: the assistant server (mcp_server/editor.py), whose tools research, brief, judge
and correct drafts but never approve or publish. It is not a site key (sdk/keys.py) and not the master key; each of the
three is refused where the others belong.

Two ways in, one key:
    direct    the app sends the key itself
    sign-in   the app opens our page, the owner enters the key once, and the app gets a short-lived token instead
Revoking the key ends both at once. Only hashes are stored.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, select, update

from lib.db import AssistantClient, AssistantKey, AssistantToken, AuditLog, Site, get_session, init_db

from sdk.service_core import _err, _iso, _site_by_slug

KEY_PREFIX = "cfta_"
MAX_ACTIVE = 50
ACCESS_SECONDS = 3600
REFRESH_SECONDS = 60 * 24 * 3600
CODE_SECONDS = 300
REQUEST_SECONDS = 900
# An app that lost the answer, or asked twice at once, may use the same refresh token again within this time. Later use
# means somebody else has a copy, and the whole sign-in ends.
REFRESH_GRACE = 60
CLIENT_DAYS = 2              # an app that registered and never finished signing in is forgotten after this
MAX_CLIENTS = 2000
_TOUCH_EVERY = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_of(value: str) -> str:
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()


def looks_like_key(value: Optional[str]) -> bool:
    return bool(value) and str(value).startswith(KEY_PREFIX)


# ---- keys ------------------------------------------------------------------------------------------------------
def _public(row: AssistantKey, slug: str, apps: List[str]) -> Dict[str, Any]:
    return {"id": row.id, "prefix": row.prefix, "label": row.label, "site": slug or None, "all_sites": row.site_id is None,
            "apps": apps, "created_at": _iso(row.created_at), "last_used_at": _iso(row.last_used_at),
            "revoked_at": _iso(row.revoked_at), "active": row.revoked_at is None}


def create_key(label: str = "", site_slug: str = "", via: str = "api") -> dict:
    """A new key for one site, or for every site when `site_slug` is empty. `key` in the answer is shown only once."""
    init_db()
    s = get_session()
    try:
        site = None
        if (site_slug or "").strip():
            site = _site_by_slug(s, site_slug.strip())
            if site is None:
                return _err(f"site '{site_slug}' not found", "run list_sites for valid slugs")
        active = s.execute(select(func.count()).select_from(AssistantKey).where(AssistantKey.revoked_at.is_(None))).scalar_one()
        if active >= MAX_ACTIVE:
            return {**_err(f"there are already {active} active assistant keys", "revoke the ones nobody uses"), "code": "invalid_state"}
        key = KEY_PREFIX + secrets.token_urlsafe(32)
        row = AssistantKey(site_id=site.id if site else None, key_hash=hash_of(key), prefix=key[:12],
                           label=" ".join((label or "").split())[:120] or "Assistant")
        s.add(row)
        s.add(AuditLog(site_id=site.id if site else None, action="assistant_key.create",
                       payload={"prefix": row.prefix, "label": row.label, "via": via}))
        s.commit()
        s.refresh(row)
        return {**_public(row, site.slug if site else "", []), "key": key,
                "note": "Copy this key now. It is shown only once and cannot be recovered."}
    finally:
        s.close()


def list_keys() -> dict:
    """Newest first, each with the apps signed in through it. Never the key or its hash."""
    init_db()
    s = get_session()
    try:
        rows = s.execute(select(AssistantKey).order_by(AssistantKey.id.desc())).scalars().all()
        slugs = dict(s.execute(select(Site.id, Site.slug)).all())
        names = {c.client_id: _app_name(c.data) for c in s.execute(select(AssistantClient)).scalars()}
        apps: Dict[int, List[str]] = {}
        for key_id, client_id in s.execute(select(AssistantToken.key_id, AssistantToken.client_id).where(
                AssistantToken.kind == "refresh", AssistantToken.used_at.is_(None), AssistantToken.expires_at > _now())).all():
            name = names.get(client_id, "An app")
            if name not in apps.setdefault(key_id, []):
                apps[key_id].append(name)
        return {"keys": [_public(r, slugs.get(r.site_id, ""), apps.get(r.id, []) if r.revoked_at is None else []) for r in rows],
                "active": sum(1 for r in rows if r.revoked_at is None)}
    finally:
        s.close()


def revoke_key(key_id: int, via: str = "api") -> dict:
    """Ends the key and every app that signed in with it."""
    init_db()
    s = get_session()
    try:
        row = s.get(AssistantKey, key_id)
        if row is None:
            return _err(f"assistant key {key_id} not found", "list the keys first")
        if row.revoked_at is None:
            row.revoked_at = _now()
            s.execute(delete(AssistantToken).where(AssistantToken.key_id == row.id))
            s.add(AuditLog(site_id=row.site_id, action="assistant_key.revoke",
                           payload={"prefix": row.prefix, "label": row.label, "via": via}))
            s.commit()
        site = s.get(Site, row.site_id) if row.site_id else None
        return {"revoked": True, **_public(row, site.slug if site else "", [])}
    finally:
        s.close()


def _who(s, row: Optional[AssistantKey]) -> Optional[Dict[str, Any]]:
    """What a live key stands for, or None."""
    if row is None or row.revoked_at is not None:
        return None
    if row.last_used_at is None or _now() - row.last_used_at > _TOUCH_EVERY:
        row.last_used_at = _now()
        s.commit()
    site = s.get(Site, row.site_id) if row.site_id else None
    return {"key_id": row.id, "label": row.label or row.prefix, "site_id": row.site_id, "site_slug": site.slug if site else ""}


def lookup(key: Optional[str]) -> Optional[Dict[str, Any]]:
    if not looks_like_key(key):
        return None
    init_db()
    s = get_session()
    try:
        return _who(s, s.execute(select(AssistantKey).where(AssistantKey.key_hash == hash_of(str(key)))).scalar_one_or_none())
    finally:
        s.close()


# ---- apps that sign in -----------------------------------------------------------------------------------------
def _app_name(data: Any) -> str:
    name = " ".join(str((data or {}).get("client_name") or "").split()) if isinstance(data, dict) else ""
    return name[:80] or "An app"


def save_client(client_id: str, data: Dict[str, Any]) -> bool:
    """False when too many unknown apps are registered. The secret kept here proves only which app is asking; without a
    code or a refresh token, both stored as hashes, it opens nothing."""
    init_db()
    s = get_session()
    try:
        used = select(AssistantToken.client_id).where(AssistantToken.client_id != "")
        s.execute(delete(AssistantClient).where(AssistantClient.created_at < _now() - timedelta(days=CLIENT_DAYS),
                                                AssistantClient.client_id.not_in(used)))
        s.execute(delete(AssistantToken).where(AssistantToken.expires_at < _now() - timedelta(days=1)))
        if s.execute(select(func.count()).select_from(AssistantClient)).scalar_one() >= MAX_CLIENTS:
            s.commit()
            return False
        s.add(AssistantClient(client_id=client_id, data=data))
        s.commit()
        return True
    finally:
        s.close()


def get_client(client_id: str) -> Optional[Dict[str, Any]]:
    init_db()
    s = get_session()
    try:
        row = s.get(AssistantClient, str(client_id or "")[:80])
        return dict(row.data or {}) if row is not None else None
    finally:
        s.close()


# ---- tokens ----------------------------------------------------------------------------------------------------
def _add(s, kind: str, seconds: int, *, key_id: Optional[int] = None, client_id: str = "", family: str = "",
         data: Optional[Dict[str, Any]] = None) -> str:
    token = secrets.token_urlsafe(32)
    s.add(AssistantToken(token_hash=hash_of(token), kind=kind, key_id=key_id, client_id=client_id, family=family,
                         data=data or {}, expires_at=_now() + timedelta(seconds=seconds)))
    return token


def _find(s, kind: str, token: str) -> Optional[AssistantToken]:
    row = s.execute(select(AssistantToken).where(AssistantToken.token_hash == hash_of(token),
                                                 AssistantToken.kind == kind)).scalar_one_or_none()
    return row if row is not None and row.expires_at > _now() else None


def _use(s, row: AssistantToken) -> bool:
    """Mark a one-time token used. True for exactly one caller, also with two requests at the same moment."""
    done = s.execute(update(AssistantToken).where(AssistantToken.id == row.id, AssistantToken.used_at.is_(None))
                     .values(used_at=_now()))
    return done.rowcount == 1


def start_request(client_id: str, data: Dict[str, Any]) -> str:
    """An app asked to sign in; the owner still has to enter a key."""
    init_db()
    s = get_session()
    try:
        token = _add(s, "request", REQUEST_SECONDS, client_id=client_id, data=data)
        s.commit()
        return token
    finally:
        s.close()


def read_request(token: str) -> Optional[Dict[str, Any]]:
    init_db()
    s = get_session()
    try:
        row = _find(s, "request", token)
        if row is None or row.used_at is not None:
            return None
        client = s.get(AssistantClient, row.client_id)
        return {**(row.data or {}), "client_id": row.client_id, "app": _app_name(client.data if client else None)}
    finally:
        s.close()


def finish_request(token: str, key: str) -> Optional[Dict[str, Any]]:
    """The owner entered `key`: turn the request into a one-time code. None when the key or the request is not valid;
    a wrong key leaves the request open for another try."""
    init_db()
    s = get_session()
    try:
        row = _find(s, "request", token)
        if row is None or row.used_at is not None or not looks_like_key(key):
            return None
        who = _who(s, s.execute(select(AssistantKey).where(AssistantKey.key_hash == hash_of(key))).scalar_one_or_none())
        if who is None or not _use(s, row):
            s.rollback()
            return None
        code = _add(s, "code", CODE_SECONDS, key_id=who["key_id"], client_id=row.client_id, data=row.data)
        client = s.get(AssistantClient, row.client_id)
        s.add(AuditLog(site_id=who["site_id"], action="assistant.connect",
                       payload={"app": _app_name(client.data if client else None), "key": who["label"]}))
        s.commit()
        return {**(row.data or {}), "code": code}
    finally:
        s.close()


def cancel_request(token: str) -> Optional[Dict[str, Any]]:
    init_db()
    s = get_session()
    try:
        row = _find(s, "request", token)
        if row is None or not _use(s, row):
            return None
        s.commit()
        return dict(row.data or {})
    finally:
        s.close()


def read_code(code: str) -> Optional[Dict[str, Any]]:
    init_db()
    s = get_session()
    try:
        row = _find(s, "code", code)
        if row is None or row.used_at is not None:
            return None
        return {**(row.data or {}), "client_id": row.client_id, "expires_at": row.expires_at.timestamp()}
    finally:
        s.close()


def _issue(s, key_id: int, client_id: str, family: str, resource: str) -> Dict[str, Any]:
    data = {"resource": resource} if resource else {}
    access = _add(s, "access", ACCESS_SECONDS, key_id=key_id, client_id=client_id, family=family, data=data)
    refresh = _add(s, "refresh", REFRESH_SECONDS, key_id=key_id, client_id=client_id, family=family, data=data)
    return {"access": access, "refresh": refresh, "expires_in": ACCESS_SECONDS}


def redeem_code(code: str, client_id: str) -> Optional[Dict[str, Any]]:
    """A code works once. Using it a second time ends what the first use got, because one of the two was not the app."""
    init_db()
    s = get_session()
    try:
        row = _find(s, "code", code)
        if row is None or row.client_id != client_id:
            return None
        family = hash_of(code)[:40]
        if not _use(s, row):
            s.execute(delete(AssistantToken).where(AssistantToken.family == family))
            s.commit()
            return None
        if _who(s, s.get(AssistantKey, row.key_id)) is None:
            return None
        out = _issue(s, row.key_id, client_id, family, str((row.data or {}).get("resource") or ""))
        s.commit()
        return out
    finally:
        s.close()


def read_refresh(token: str, client_id: str) -> Optional[Dict[str, Any]]:
    init_db()
    s = get_session()
    try:
        row = _find(s, "refresh", token)
        if row is None or row.client_id != client_id or _who(s, s.get(AssistantKey, row.key_id)) is None:
            return None
        return {"client_id": row.client_id, "expires_at": int(row.expires_at.timestamp())}
    finally:
        s.close()


def rotate_refresh(token: str, client_id: str) -> Optional[Dict[str, Any]]:
    init_db()
    s = get_session()
    try:
        row = _find(s, "refresh", token)
        if row is None or row.client_id != client_id or _who(s, s.get(AssistantKey, row.key_id)) is None:
            return None
        if not _use(s, row):
            s.refresh(row)
            if row.used_at is None or (_now() - row.used_at).total_seconds() > REFRESH_GRACE:
                s.execute(delete(AssistantToken).where(AssistantToken.family == row.family))
                s.add(AuditLog(action="assistant.sign_in_ended", payload={"why": "an old sign-in token was used again"}))
                s.commit()
                return None
        out = _issue(s, row.key_id, client_id, row.family, str((row.data or {}).get("resource") or ""))
        s.commit()
        return out
    finally:
        s.close()


def read_access(token: str) -> Optional[Dict[str, Any]]:
    """Who is behind a token or a key: {key_id, label, site_id, site_slug, app, client_id, expires_at}, or None."""
    if looks_like_key(token):
        who = lookup(token)
        return {**who, "app": "", "client_id": f"key-{who['key_id']}", "expires_at": None, "resource": ""} if who else None
    init_db()
    s = get_session()
    try:
        row = _find(s, "access", token)
        who = _who(s, s.get(AssistantKey, row.key_id)) if row is not None and row.key_id else None
        if who is None:
            return None
        client = s.get(AssistantClient, row.client_id)
        return {**who, "app": _app_name(client.data if client else None), "client_id": row.client_id,
                "expires_at": int(row.expires_at.timestamp()), "resource": str((row.data or {}).get("resource") or "")}
    finally:
        s.close()


def end_sign_in(token: str) -> None:
    """The app signed out: its access and refresh tokens go together."""
    init_db()
    s = get_session()
    try:
        row = s.execute(select(AssistantToken).where(AssistantToken.token_hash == hash_of(token),
                                                     AssistantToken.kind.in_(("access", "refresh")))).scalar_one_or_none()
        if row is not None:
            s.execute(delete(AssistantToken).where(AssistantToken.family == row.family))
            s.commit()
    finally:
        s.close()

