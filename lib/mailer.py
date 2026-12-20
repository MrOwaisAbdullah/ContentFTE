"""Resend email for console account links (reset, invite, "your password changed").

Resend is called over HTTPS with the standard library, so the engine needs no new dependency.
Configuration (all optional):
    RESEND_API_KEY      the API key from resend.com
    MAIL_FROM           e.g. "ContentFTE <no-reply@octively.com>"
    CONSOLE_PUBLIC_URL  e.g. "https://content.octively.com" (used to build the links)

When it is not configured, `configured()` is False and the console shows a copyable one-time link
instead. A send failure is reported as `{"ok": False, "error": ...}` and never raised: a password
change must not fail because the mail provider is down. The API key is never logged.
"""
from __future__ import annotations

import html
import json
import logging
import os
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT_S = 10


def api_key() -> str:
    return (os.environ.get("RESEND_API_KEY") or "").strip()


def mail_from() -> str:
    return (os.environ.get("MAIL_FROM") or "").strip()


def public_url() -> str:
    return (os.environ.get("CONSOLE_PUBLIC_URL") or "").strip().rstrip("/")


def configured() -> bool:
    return bool(api_key() and mail_from())


def _transport(payload: dict, key: str) -> dict:
    """Default transport: one HTTPS POST to Resend. Tests replace this through `send(..., transport=)`."""
    request = urllib.request.Request(
        RESEND_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "contentfte-engine"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            body = response.read(2000).decode("utf-8", "replace")
            return {"ok": 200 <= response.status < 300, "status": response.status, "body": body}
    except urllib.error.HTTPError as exc:
        detail = exc.read(500).decode("utf-8", "replace") if exc.fp else ""
        return {"ok": False, "status": exc.code, "error": f"resend rejected the email ({exc.code}) {detail}".strip()}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"ok": False, "error": f"resend unreachable: {type(exc).__name__}"}


def send(to: str, subject: str, html_body: str, text_body: str = "", *,
         transport=None) -> dict:
    """Send one email. Returns {"ok": bool, ...}; never raises."""
    if not to:
        return {"ok": False, "error": "no recipient"}
    key = api_key()
    sender = mail_from()
    if not key or not sender:
        return {"ok": False, "error": "email is not configured (RESEND_API_KEY / MAIL_FROM)"}
    payload = {"from": sender, "to": [to], "subject": subject, "html": html_body,
               "text": text_body or _plain(html_body)}
    try:
        result = (transport or _transport)(payload, key)
    except Exception as exc:  # noqa: BLE001 - mail must never break an account action
        logger.warning("mail send failed: %s", type(exc).__name__)
        return {"ok": False, "error": f"mail transport failed: {type(exc).__name__}"}
    if not result.get("ok"):
        logger.warning("mail send refused: %s", str(result.get("error") or "")[:200])
    return result


def _plain(html_body: str) -> str:
    """A readable text fallback for clients that do not render HTML."""
    import re

    text = re.sub(r"<br\s*/?>", "\n", html_body)
    text = re.sub(r"</p>", "\n\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def _layout(title: str, body: str) -> str:
    return (
        "<!doctype html><html><body style=\"margin:0;padding:24px;background:#0e1015;"
        "font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#f4f0ea\">"
        "<div style=\"max-width:520px;margin:0 auto;background:#151822;border:1px solid #2a2f3d;"
        "border-radius:14px;padding:28px\">"
        "<div style=\"font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#f2643a;"
        "font-weight:700\">ContentFTE Console</div>"
        f"<h1 style=\"font-size:20px;margin:12px 0 8px\">{html.escape(title)}</h1>"
        f"<div style=\"font-size:14px;line-height:1.65;color:#c9cbd3\">{body}</div>"
        "<p style=\"margin-top:22px;font-size:11px;color:#686d79\">If you did not ask for this, ignore "
        "the email; nothing changes until the link is used.</p>"
        "</div></body></html>"
    )


def _button(link: str, label: str) -> str:
    safe = html.escape(link, quote=True)
    return (
        f"<p style=\"margin:20px 0\"><a href=\"{safe}\" style=\"display:inline-block;background:#f2643a;"
        "color:#fff;text-decoration:none;padding:11px 18px;border-radius:8px;font-weight:600\">"
        f"{html.escape(label)}</a></p>"
        f"<p style=\"font-size:12px;color:#8b8f9a;word-break:break-all\">{safe}</p>"
    )


def reset_email(link: str) -> tuple[str, str, str]:
    subject = "Reset your ContentFTE console password"
    body = (
        "<p>Someone asked to reset the password for your console account. The link works once and "
        "expires in 30 minutes.</p>" + _button(link, "Choose a new password")
    )
    text = f"Reset your ContentFTE console password (valid once, 30 minutes):\n\n{link}\n"
    return subject, _layout("Reset your password", body), text


def invite_email(link: str, *, actor: str = "") -> tuple[str, str, str]:
    who = f" by {html.escape(actor)}" if actor else ""
    subject = "You have been invited to the ContentFTE console"
    body = (
        f"<p>An account was created for you{who}. Choose a password to finish setting it up. The link "
        "works once and expires in 3 days.</p>" + _button(link, "Set my password")
    )
    text = f"You have been invited to the ContentFTE console (valid once, 3 days):\n\n{link}\n"
    return subject, _layout("You are invited", body), text


def changed_email(name: str) -> tuple[str, str, str]:
    subject = "Your ContentFTE console password changed"
    body = (
        f"<p>The password for <strong>{html.escape(name)}</strong> was just changed. Every existing "
        "session was signed out.</p><p>If this was not you, contact the console owner immediately.</p>"
    )
    text = f"The password for {name} was just changed. Every existing session was signed out.\n"
    return subject, _layout("Password changed", body), text
