"""Ask a provider whether it accepts a key, before the key is saved.

`check(values)` takes the engine-setting names (lib/platform_settings.py) with the values somebody just typed and
returns `(refused, unchecked)`: {name: a sentence for the person}. Only a clear "no" from the provider is a refusal; a
timeout, a busy provider or a used-up quota says nothing about the key, so that key is saved with a note.

Every request reads account or key details. None of them writes, sends a message or spends credits, except Pexels,
which has no such address: one photo is asked for, out of an hourly allowance. The answers never contain the key.
"""
from __future__ import annotations

import base64
import json
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

TIMEOUT_S = 10
GOOGLE_MODELS = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"
SEARCH_CONSOLE_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"

# (True, "") accepted, (False, why) refused, (None, why) could not tell
Verdict = Tuple[Optional[bool], str]


def _ask(provider: str, url: str, headers: Dict[str, str], refusals: tuple = (401, 403)) -> Verdict:
    import requests
    try:
        r = requests.get(url, headers=headers, timeout=TIMEOUT_S, allow_redirects=False)
    except requests.RequestException:
        return None, f"{provider} could not be reached, so the key was saved without a test."
    except (ValueError, UnicodeError):               # characters that cannot be sent at all: a bad copy
        return False, f"This does not look like a {provider} key. Copy it again."
    if r.status_code in refusals:
        return False, f"{provider} refused this key. Check that you copied all of it."
    if r.status_code == 200 or r.status_code == 429:
        return True, ""
    return None, f"{provider} answered with an error (HTTP {r.status_code}), so the key was saved without a test."


def _tavily(key: str, _: Mapping[str, str]) -> Verdict:
    return _ask("Tavily", "https://api.tavily.com/usage", {"Authorization": f"Bearer {key}"})


def _openrouter(key: str, _: Mapping[str, str]) -> Verdict:
    return _ask("OpenRouter", "https://openrouter.ai/api/v1/key", {"Authorization": f"Bearer {key}"})


def _gemini(key: str, _: Mapping[str, str]) -> Verdict:
    return _ask("Google Gemini", GOOGLE_MODELS, {"x-goog-api-key": key}, (400, 401, 403))


def _pexels(key: str, _: Mapping[str, str]) -> Verdict:
    return _ask("Pexels", "https://api.pexels.com/v1/curated?per_page=1", {"Authorization": key})


def _discord(url: str, _: Mapping[str, str]) -> Verdict:
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or host not in ("discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com") \
            or "/webhooks/" not in parts.path:
        return False, "This is not a Discord webhook address. It starts with https://discord.com/api/webhooks/."
    ok, _why = _ask("Discord", url, {}, (401, 403, 404))
    if ok is False:
        return False, "Discord does not know this webhook. It may have been deleted; copy the address again."
    return ok, _why


def _cloudflare(token: str, values: Mapping[str, str]) -> Verdict:
    account = (values.get("CLOUDFLARE_ACCOUNT_ID") or os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    token = token or (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    if not token or not account:
        return True, ""                               # only half of the pair so far: nothing to test yet
    if not account.isalnum():
        return False, "The Cloudflare account ID is only letters and numbers. Copy it from the Cloudflare dashboard."
    import requests
    try:
        r = requests.get(f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/models/search?per_page=1",
                         headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT_S, allow_redirects=False)
    except requests.RequestException:
        return None, "Cloudflare could not be reached, so the token was saved without a test."
    except (ValueError, UnicodeError):
        return False, "This does not look like a Cloudflare token. Copy it again."
    if r.status_code in (200, 429):
        return True, ""
    if r.status_code in (400, 401, 403, 404):
        return False, ("Cloudflare refused this token for this account. Check the token, that it has the Workers AI "
                       "permission, and that the account ID belongs to the same account.")
    return None, f"Cloudflare answered with an error (HTTP {r.status_code}), so the token was saved without a test."


def google_login(raw: str) -> Dict[str, Any]:
    """The service-account file as a dict, or ValueError with a sentence for the person who pasted it."""
    try:
        info = json.loads(raw)
    except ValueError:
        raise ValueError("This is not the Google key file. Open the .json file you downloaded and paste all of it.") \
            from None
    if not isinstance(info, dict) or info.get("type") != "service_account":
        raise ValueError("This is a different Google file. You need the JSON key of a service account.")
    missing = [k for k in ("client_email", "private_key", "token_uri") if not str(info.get(k) or "").strip()]
    if missing:
        raise ValueError(f"The Google key file is incomplete ({', '.join(missing)} is missing). Paste all of it.")
    if str(info["token_uri"]) != "https://oauth2.googleapis.com/token":
        raise ValueError("The Google key file has an unknown sign-in address. Download a new key from Google.")
    return info


def _google(raw: str, _: Mapping[str, str]) -> Verdict:
    try:
        info = google_login(raw)
    except ValueError as exc:
        return False, str(exc)
    from google.auth.exceptions import RefreshError, TransportError
    from google.auth.transport.requests import Request
    from google.oauth2.service_account import Credentials
    try:
        Credentials.from_service_account_info(info, scopes=[SEARCH_CONSOLE_SCOPE]).refresh(Request())
    except TransportError:
        return None, "Google could not be reached, so the login was saved without a test."
    except RefreshError:
        return False, "Google refused this login. The key may have been deleted; create a new one and paste it."
    except ValueError:
        return False, "The private key in this file is damaged. Download the file again and paste all of it."
    return True, ""


def _dataforseo(password: str, values: Mapping[str, str]) -> Verdict:
    login = values.get("DATAFORSEO_LOGIN") or os.environ.get("DATAFORSEO_LOGIN", "")
    if not login:
        return False, "Add the DataForSEO login too: it is the email shown on their API access page."
    pair = base64.b64encode(f"{login}:{password}".encode()).decode()
    # Their account page: it costs nothing and needs a working login.
    return _ask("DataForSEO", "https://api.dataforseo.com/v3/appendix/user_data", {"Authorization": f"Basic {pair}"})


CHECKS: Dict[str, Callable[[str, Mapping[str, str]], Verdict]] = {
    "DATAFORSEO_PASSWORD": _dataforseo,
    "TAVILY_API_KEY": _tavily,
    "OPENROUTER_API_KEY": _openrouter,
    "GEMINI_API_KEY": _gemini,
    "PEXELS_API_KEY": _pexels,
    "DISCORD_WEBHOOK_URL": _discord,
    "CLOUDFLARE_API_TOKEN": _cloudflare,
    "SEARCH_CONSOLE_CREDENTIALS": _google,
}


def check(values: Mapping[str, Any]) -> Tuple[Dict[str, str], Dict[str, str]]:
    """(refused, unchecked) for the typed values. Blank values and names without a check are skipped."""
    typed = {k: str(v or "").strip() for k, v in (values or {}).items()}
    todo = {k: typed[k] for k in CHECKS if typed.get(k)}
    # A new account ID changes what the saved token can reach, so the pair is tested again.
    if typed.get("CLOUDFLARE_ACCOUNT_ID") and "CLOUDFLARE_API_TOKEN" not in todo:
        todo["CLOUDFLARE_API_TOKEN"] = ""
    if not todo:
        return {}, {}
    with ThreadPoolExecutor(max_workers=len(todo)) as pool:
        verdicts = dict(zip(todo, pool.map(lambda k: CHECKS[k](todo[k], typed), todo)))
    return ({k: why for k, (ok, why) in verdicts.items() if ok is False},
            {k: why for k, (ok, why) in verdicts.items() if ok is None})
