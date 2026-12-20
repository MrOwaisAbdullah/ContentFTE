"""Console accounts: hashing, password policy, sign-in, reset/invite tokens and user management.

The engine owns accounts because it owns the database (docs/auth-improvements-plan.md). The console
is stateless: it calls the `/sdk/v1/console/*` routes with its master key and this module does the
work. Everything here is synchronous and takes a SQLAlchemy session, so the same functions serve the
SDK routes and the tests.

Security notes
--------------
* scrypt with a per-password salt; comparison is constant time (`hmac.compare_digest`).
* Only the SHA-256 of a reset/invite token is stored. Tokens are single use and expire.
* `forgot` always answers the same way, so it cannot be used to discover accounts.
* Failed sign-ins for one name are counted in the database: 10 in 15 minutes locks the name for the
  rest of that window (the console keeps its own per-IP limit on top).
* The last active owner can never be disabled, demoted or deleted.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from lib.db import AuditLog, AuthToken, ConsoleUser, LoginEvent

ROLES = ("client", "reviewer", "owner")
MIN_PASSWORD = 12
RESET_TTL = timedelta(minutes=30)
INVITE_TTL = timedelta(days=3)
RESET_EMAILS_PER_HOUR = 3
LOCK_MAX_FAILURES = 10
LOCK_WINDOW = timedelta(minutes=15)

# A short list of passwords that are common enough to be guessed first. The real defence is the
# 12-character minimum; this stops the obvious "passwordpassword" style choices.
COMMON_PASSWORDS = frozenset(
    p.lower()
    for p in (
        "passwordpassword", "password1234", "123456789012", "qwertyuiop12", "letmeinletmein",
        "administrator", "welcome12345", "changeme1234", "iloveyou1234", "abcd12345678",
        "password123!", "p@ssw0rd1234", "qwerty123456", "1qaz2wsx3edc", "zaq12wsxcde3",
        "monkey123456", "dragon123456", "football1234", "baseball1234", "sunshine1234",
        "princess1234", "superman1234", "trustno1trustno1", "starwars1234", "whatever1234",
    )
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,39}$")

SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


class AccountError(Exception):
    """A refused account operation. `code` is machine-readable; `status` is the HTTP status."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_name(name: str) -> str:
    return (name or "").strip().lower()


def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


def validate_name(name: str) -> str:
    name = normalize_name(name)
    if not _NAME_RE.match(name):
        raise AccountError("invalid_name", "Use 1-40 lowercase letters, digits, dots, dashes or underscores.")
    return name


def validate_email(email: str | None) -> str | None:
    email = normalize_email(email)
    if not email:
        return None
    if len(email) > 254 or not _EMAIL_RE.match(email):
        raise AccountError("invalid_email", "That does not look like an email address.")
    return email


def validate_role(role: str) -> str:
    role = (role or "").strip().lower()
    if role not in ROLES:
        raise AccountError("invalid_role", f"Role must be one of {', '.join(ROLES)}.")
    return role


def hash_password(password: str) -> str:
    """scrypt hash, self-describing so the parameters can change without breaking old rows."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time check of a password against a stored hash. Malformed hashes fail closed."""
    if not password or not stored:
        return False
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = bytes.fromhex(digest_hex)
        got = hashlib.scrypt(
            password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
            n=int(n), r=int(r), p=int(p), dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


def password_problem(password: str, name: str = "") -> str | None:
    """The policy in one place: length, the user's own name, and a short common-password list."""
    if len(password or "") < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS:
        return "That password is too common. Choose something less predictable."
    clean_name = normalize_name(name)
    if len(clean_name) >= 3 and clean_name in lowered:
        return "Do not include your user name in the password."
    return None


def _require_policy(password: str, name: str) -> None:
    problem = password_problem(password, name)
    if problem:
        raise AccountError("weak_password", problem)


def token_hash(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def public_user(row: ConsoleUser) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "email": row.email or "",
        "role": row.role,
        "disabled": bool(row.disabled),
        "has_password": bool(row.password_hash),
        "session_version": int(row.session_version or 1),
        "last_login_at": row.last_login_at.isoformat() if row.last_login_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _audit(session, action: str, actor: str, **payload) -> None:
    body = {k: v for k, v in payload.items() if v is not None}
    if actor:
        body["actor"] = actor
    session.add(AuditLog(action=action, payload=body))


def get_user(session, name: str) -> ConsoleUser | None:
    return session.execute(
        select(ConsoleUser).where(ConsoleUser.name == normalize_name(name))
    ).scalars().first()


def get_user_by_id(session, user_id: int) -> ConsoleUser | None:
    return session.get(ConsoleUser, int(user_id))


def session_state(session, name: str) -> dict | None:
    """What the console's session check needs, or None when the name has no database account."""
    row = get_user(session, name)
    if row is None:
        return None
    return {
        "name": row.name,
        "email": row.email or "",
        "role": row.role,
        "session_version": int(row.session_version or 1),
        "disabled": bool(row.disabled),
    }


def _active_owners(session, exclude_id: int | None = None) -> int:
    stmt = select(func.count(ConsoleUser.id)).where(
        ConsoleUser.role == "owner", ConsoleUser.disabled.is_(False)
    )
    if exclude_id is not None:
        stmt = stmt.where(ConsoleUser.id != exclude_id)
    return int(session.execute(stmt).scalar() or 0)


def create_user(
    session,
    *,
    name: str,
    role: str = "client",
    email: str | None = None,
    password: str | None = None,
    actor: str = "",
) -> ConsoleUser:
    """Create an account. `password=None` makes an invite-only account (no usable password yet)."""
    name = validate_name(name)
    role = validate_role(role)
    email = validate_email(email)
    if password is not None:
        _require_policy(password, name)
    if get_user(session, name) is not None:
        raise AccountError("name_taken", "That user name already exists.", 409)
    if email and session.execute(
        select(ConsoleUser.id).where(ConsoleUser.email == email)
    ).scalars().first() is not None:
        raise AccountError("email_taken", "That email is already used by another account.", 409)
    row = ConsoleUser(
        name=name,
        email=email,
        role=role,
        password_hash=hash_password(password) if password else "",
        disabled=False,
        session_version=1,
    )
    session.add(row)
    session.flush()
    _audit(session, "console.user.create", actor, name=name, role=role, email=email)
    session.commit()
    return row


def set_password(session, user: ConsoleUser, password: str, *, actor: str = "",
                 sign_out_everywhere: bool = True) -> ConsoleUser:
    _require_policy(password, user.name)
    user.password_hash = hash_password(password)
    if sign_out_everywhere:
        user.session_version = int(user.session_version or 1) + 1
    _audit(session, "console.user.password", actor, name=user.name,
           signed_out_everywhere=sign_out_everywhere)
    session.commit()
    return user


def bump_session_version(session, user: ConsoleUser, *, actor: str = "") -> ConsoleUser:
    user.session_version = int(user.session_version or 1) + 1
    _audit(session, "console.user.sign_out_everywhere", actor, name=user.name)
    session.commit()
    return user


def _record_login(session, name: str, ok: bool, ip: str, user_agent: str, reason: str) -> None:
    session.add(LoginEvent(
        name=normalize_name(name)[:40], ok=ok, ip=(ip or "")[:64],
        user_agent=(user_agent or "")[:300], reason=(reason or "")[:60], at=_now(),
    ))
    session.commit()


def _locked(session, name: str, now: datetime | None = None) -> bool:
    now = now or _now()
    count = session.execute(
        select(func.count(LoginEvent.id)).where(
            LoginEvent.name == normalize_name(name),
            LoginEvent.ok.is_(False),
            LoginEvent.at >= now - LOCK_WINDOW,
        )
    ).scalar()
    return int(count or 0) >= LOCK_MAX_FAILURES


def verify_login(session, name: str, password: str, *, ip: str = "", user_agent: str = "") -> dict:
    """Check a database account. Unknown names return `reason="unknown"` so the console can fall
    back to CONSOLE_USERS; every attempt is recorded either way."""
    name = normalize_name(name)
    if not name:
        _record_login(session, name, False, ip, user_agent, "missing_name")
        return {"ok": False, "reason": "unknown"}
    row = get_user(session, name)
    if row is None:
        _record_login(session, name, False, ip, user_agent, "unknown")
        return {"ok": False, "reason": "unknown"}
    if _locked(session, name):
        _record_login(session, name, False, ip, user_agent, "locked")
        return {"ok": False, "reason": "locked"}
    if row.disabled:
        _record_login(session, name, False, ip, user_agent, "disabled")
        return {"ok": False, "reason": "disabled"}
    if not verify_password(password, row.password_hash):
        _record_login(session, name, False, ip, user_agent, "bad_password")
        return {"ok": False, "reason": "invalid"}
    row.last_login_at = _now()
    _record_login(session, name, True, ip, user_agent, "")
    return {"ok": True, "user": public_user(row)}


def _make_token(session, user: ConsoleUser, kind: str) -> str:
    token = secrets.token_urlsafe(32)
    ttl = RESET_TTL if kind == "reset" else INVITE_TTL
    session.add(AuthToken(
        user_id=user.id, kind=kind, token_hash=token_hash(token),
        expires_at=_now() + ttl,
    ))
    return token


def reset_link(session, user: ConsoleUser, base_url: str, *, kind: str = "reset",
               actor: str = "") -> str:
    """Create a one-time link an owner can copy from the Users page (no email involved)."""
    token = _make_token(session, user, kind)
    _audit(session, "console.user.reset_link", actor, name=user.name, kind=kind)
    session.commit()
    return reset_url(base_url, token)


def reset_url(base_url: str, token: str) -> str:
    base = (base_url or os.environ.get("CONSOLE_PUBLIC_URL", "")).strip().rstrip("/")
    return f"{base}/login/reset?token={token}" if base else f"/login/reset?token={token}"


def consume_token(session, token: str, *, kind: str | None = None) -> ConsoleUser:
    digest = token_hash(token)
    row = session.execute(select(AuthToken).where(AuthToken.token_hash == digest)).scalars().first()
    if row is None:
        raise AccountError("bad_token", "This link is not valid.", 400)
    if kind and row.kind != kind:
        raise AccountError("bad_token", "This link is not valid.", 400)
    if row.used_at is not None:
        raise AccountError("used_token", "This link has already been used.", 400)
    if row.expires_at is not None:
        expires = row.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= _now():
            raise AccountError("expired_token", "This link has expired.", 400)
    user = session.get(ConsoleUser, row.user_id)
    if user is None or user.disabled:
        raise AccountError("bad_token", "This link is not valid.", 400)
    row.used_at = _now()
    session.commit()
    return user


def reset_with_token(session, token: str, password: str, *, actor: str = "") -> ConsoleUser:
    user = consume_token(session, token)
    return set_password(session, user, password, actor=actor or user.name)


def change_password(session, name: str, current: str, new: str, *, actor: str = "") -> ConsoleUser:
    user = get_user(session, name)
    if user is None or user.disabled or not verify_password(current, user.password_hash):
        raise AccountError("bad_credentials", "The current password is not correct.", 401)
    return set_password(session, user, new, actor=actor or user.name)


def claim(session, *, name: str, email: str, password: str, role: str = "client",
          actor: str = "") -> ConsoleUser:
    """Move a CONSOLE_USERS account into the database, with a real password."""
    return create_user(session, name=name, email=email, password=password, role=role, actor=actor)


def forgot(session, identifier: str, *, base_url: str = "", actor: str = "") -> dict:
    """Always `{"ok": True}`. When the account exists and mail is configured, send one reset link;
    at most three per account per hour."""
    ident = (identifier or "").strip().lower()
    if not ident:
        return {"ok": True}
    row = get_user(session, ident)
    if row is None or row.disabled or not row.email:
        return {"ok": True}
    recent = session.execute(
        select(func.count(AuthToken.id)).where(
            AuthToken.user_id == row.id,
            AuthToken.kind == "reset",
            AuthToken.created_at >= _now() - timedelta(hours=1),
        )
    ).scalar()
    if int(recent or 0) >= RESET_EMAILS_PER_HOUR:
        return {"ok": True}
    token = _make_token(session, row, "reset")
    _audit(session, "console.user.forgot", actor, name=row.name)
    session.commit()
    from lib import mailer  # local import: mailer is optional configuration

    if mailer.configured():
        subject, html, text = mailer.reset_email(reset_url(base_url, token))
        mailer.send(row.email, subject, html, text)
    return {"ok": True}


def invite(session, *, name: str, email: str, role: str, base_url: str = "",
           actor: str = "") -> dict:
    user = create_user(session, name=name, email=email, role=role, password=None, actor=actor)
    token = _make_token(session, user, "invite")
    _audit(session, "console.user.invite", actor, name=user.name, role=user.role)
    session.commit()
    link = reset_url(base_url, token)
    from lib import mailer

    sent = False
    if mailer.configured():
        subject, html, text = mailer.invite_email(link, actor=actor)
        sent = bool(mailer.send(user.email or "", subject, html, text).get("ok"))
    return {"ok": True, "user": public_user(user), "invite_url": link if not sent else "",
            "mail_sent": sent}


def update_user(session, user_id: int, *, role: str | None = None, disabled: bool | None = None,
                email: str | None = None, actor: str = "") -> ConsoleUser:
    user = get_user_by_id(session, user_id)
    if user is None:
        raise AccountError("not_found", "User not found.", 404)
    changed = []
    if role is not None:
        role = validate_role(role)
        if role != user.role:
            if user.role == "owner" and role != "owner" and _active_owners(session, user.id) == 0:
                raise AccountError("last_owner", "The last active owner cannot be demoted.", 409)
            user.role = role
            changed.append("role")
    if disabled is not None and bool(disabled) != bool(user.disabled):
        if disabled and user.role == "owner" and _active_owners(session, user.id) == 0:
            raise AccountError("last_owner", "The last active owner cannot be disabled.", 409)
        user.disabled = bool(disabled)
        changed.append("disabled")
    if email is not None:
        clean = validate_email(email)
        if clean and session.execute(
            select(ConsoleUser.id).where(ConsoleUser.email == clean, ConsoleUser.id != user.id)
        ).scalars().first() is not None:
            raise AccountError("email_taken", "That email is already used by another account.", 409)
        if clean != (user.email or None):
            user.email = clean
            changed.append("email")
    if changed:
        user.session_version = int(user.session_version or 1) + 1
        _audit(session, "console.user.update", actor, name=user.name, fields=changed)
        session.commit()
    return user


def delete_user(session, user_id: int, *, actor: str = "") -> None:
    user = get_user_by_id(session, user_id)
    if user is None:
        raise AccountError("not_found", "User not found.", 404)
    if user.role == "owner" and not user.disabled and _active_owners(session, user.id) == 0:
        raise AccountError("last_owner", "The last active owner cannot be deleted.", 409)
    session.query(AuthToken).filter(AuthToken.user_id == user.id).delete()
    session.query(LoginEvent).filter(LoginEvent.name == user.name).delete()
    name = user.name
    session.delete(user)
    _audit(session, "console.user.delete", actor, name=name)
    session.commit()


def list_users(session) -> list[dict]:
    rows = session.execute(select(ConsoleUser).order_by(ConsoleUser.name)).scalars().all()
    return [public_user(r) for r in rows]


def recent_logins(session, limit: int = 50) -> list[dict]:
    rows = session.execute(
        select(LoginEvent).order_by(LoginEvent.at.desc()).limit(max(1, min(limit, 200)))
    ).scalars().all()
    return [
        {"id": r.id, "name": r.name, "ok": bool(r.ok), "ip": r.ip,
         "user_agent": r.user_agent, "reason": r.reason,
         "at": r.at.isoformat() if r.at else None}
        for r in rows
    ]
