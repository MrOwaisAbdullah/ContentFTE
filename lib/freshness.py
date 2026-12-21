"""Honest `dateModified` (plan SEO-08 / SEO-19).

Two defects: the engine passed the *publish* date as `dateModified` (so it never
differed from `datePublished`, and Google/AI engines never saw a refresh), and the
refresh playbook said to "bump dateModified" unconditionally — which Google lists as
a warning sign when the page didn't materially change.

So: record `meta["modified_at"]` only when the text changed *substantively*, and report
that as `dateModified`. Pure functions, no I/O.
"""
from __future__ import annotations

import difflib
import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Optional

# Share of the article's words that must differ before an edit counts as a real update.
# Fixing a typo or reflowing whitespace is not a content update.
MIN_CHANGE_RATIO = 0.03

_WORD_RE = re.compile(r"[\w'’-]+")


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RE.findall(text or "")]


def change_ratio(old: str, new: str) -> float:
    """0.0 (identical words) .. 1.0 (nothing in common), at word level."""
    a, b = _words(old), _words(new)
    if not a and not b:
        return 0.0
    return 1.0 - difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def substantive_change(old: str, new: str, min_ratio: float = MIN_CHANGE_RATIO) -> bool:
    return change_ratio(old, new) >= min_ratio


def content_hash(text: str) -> str:
    """Stable hash of the normalized word sequence (whitespace/typo-insensitive at word level)."""
    return hashlib.sha256(" ".join(_words(text)).encode("utf-8")).hexdigest()


def bump_modified(meta: dict, old_text: str, new_text: str, *, now: Optional[datetime] = None) -> dict:
    """Return `meta` (a copy) with `modified_at` set to now iff the edit was substantive.

    Also records the before/after content hashes and the change ratio, so a later audit can
    check that a `dateModified` claim is backed by a real diff rather than only a date edit."""
    out = dict(meta or {})
    ratio = change_ratio(old_text, new_text)
    if ratio >= MIN_CHANGE_RATIO:
        out["modified_at"] = (now or datetime.now(timezone.utc)).isoformat()
        out["modified_hash"] = content_hash(new_text)
        out["modified_from_hash"] = content_hash(old_text)
        out["modified_change_ratio"] = round(ratio, 4)
    return out


def modified_evidence(meta: Any, content_md: str) -> dict:
    """Check that a recorded `modified_at` is backed by a substantive content diff.

    Returns {"flagged": bool, "reasons": [str]}. Legacy `modified_at` values without the
    hash/ratio evidence are flagged: the gate warns (never blocks) so the operator can check
    whether the date was changed without a real change."""
    m = meta if isinstance(meta, dict) else {}
    if not m.get("modified_at"):
        return {"flagged": False, "reasons": []}
    reasons: list[str] = []
    from_h = str(m.get("modified_from_hash") or "").strip()
    to_h = str(m.get("modified_hash") or "").strip()
    ratio = m.get("modified_change_ratio")
    if not from_h or not to_h or ratio is None:
        reasons.append("no content-diff evidence recorded (missing modified_hash, "
                       "modified_from_hash or modified_change_ratio)")
    if from_h and to_h and from_h == to_h:
        reasons.append("recorded before/after content hashes are identical")
    if ratio is not None:
        try:
            if float(ratio) < MIN_CHANGE_RATIO:
                reasons.append(f"recorded change ratio {float(ratio):.3f} is below the "
                               f"substantive threshold {MIN_CHANGE_RATIO}")
        except (TypeError, ValueError):
            reasons.append("recorded change ratio is not numeric")
    current = content_hash(content_md or "")
    if from_h and current == from_h:
        reasons.append("current content matches the pre-edit hash (the content was reverted "
                       "or never changed)")
    return {"flagged": bool(reasons), "reasons": reasons}


def date_change_without_diff(meta: Any, content_md: str) -> bool:
    """True when `meta["modified_at"]` is set but no substantive content diff backs it."""
    return bool(modified_evidence(meta, content_md).get("flagged"))


def effective_modified(meta: Any, published_at: Optional[str], created_at: Optional[str]) -> Optional[str]:
    """`modified_at` if the content was ever substantively updated, else the publish date,
    else creation. Never earlier than the publish date."""
    m = (meta or {}).get("modified_at") if isinstance(meta, dict) else None
    base = published_at or created_at
    if m and base and str(m) < str(base):
        return base
    return m or base
