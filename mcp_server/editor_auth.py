"""Sign-in for apps that connect to the assistant server over the internet (OAuth, on top of the `mcp` library).

Claude, ChatGPT, Gemini and Grok can open our sign-in page. The owner enters an assistant key there once (made in the
console), and the app gets a token of its own that lasts an hour and renews itself. Apps that can send a key directly
skip all this. The library does the protocol: PKCE, redirect matching, one client per secret. This file only connects it
to our store (sdk/assistant_keys.py), where revoking the key ends every sign-in made with it.
"""
from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

from mcp.server.auth.provider import (AccessToken, AuthorizationCode, AuthorizationParams, AuthorizeError, RefreshToken,
                                      RegistrationError, TokenError, construct_redirect_uri)
from mcp.shared.auth import InvalidRedirectUriError, OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl

from sdk import assistant_keys as store

SCOPE = "contentfte"
LOOPBACK = ("127.0.0.1", "localhost", "[::1]", "::1")
_UNSAFE = ("javascript", "data", "file", "vbscript", "blob", "about", "view-source")


def redirect_allowed(uri: str) -> bool:
    """https anywhere, plain http only back to the same computer, or an app's own address (cursor://...)."""
    parts = urlsplit(uri)
    if parts.fragment or parts.username or parts.password:
        return False
    if parts.scheme == "https":
        return bool(parts.hostname)
    if parts.scheme == "http":
        return parts.hostname in LOOPBACK
    return bool(re.match(r"^[a-z][a-z0-9+.-]{2,}$", parts.scheme)) and parts.scheme not in _UNSAFE


def _same_but_port(a: str, b: str) -> bool:
    x, y = urlsplit(a), urlsplit(b)
    return x.scheme == y.scheme == "http" and x.hostname == y.hostname and x.hostname in LOOPBACK and (x.path, x.query) == (y.path, y.query)


class Client(OAuthClientInformationFull):
    """There is one permission, so an app that asks for others gets this one instead of an error. And an app on the
    owner's computer listens on a different port each time, which the standard allows (RFC 8252, 7.3)."""

    def validate_scope(self, requested_scope: Optional[str]) -> list[str]:
        return [SCOPE]

    def validate_redirect_uri(self, redirect_uri: Optional[AnyUrl]) -> AnyUrl:
        try:
            return super().validate_redirect_uri(redirect_uri)
        except InvalidRedirectUriError:
            if redirect_uri is not None and any(_same_but_port(str(redirect_uri), str(u)) for u in self.redirect_uris or []):
                return redirect_uri
            raise


class Provider:
    """The methods the `mcp` library calls. Everything that touches the database runs in a thread."""

    def __init__(self, public_url: str):
        self.public_url = public_url.rstrip("/")

    async def get_client(self, client_id: str) -> Optional[Client]:
        data = await asyncio.to_thread(store.get_client, client_id)
        return Client.model_validate(data) if data else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris = [str(u) for u in client_info.redirect_uris or []]
        if not uris or len(uris) > 10 or not all(len(u) <= 500 and redirect_allowed(u) for u in uris):
            raise RegistrationError("invalid_redirect_uri", "use https addresses, or http on this computer only")
        client_info.scope = SCOPE
        kept = client_info.model_dump(mode="json", exclude_none=True, include={
            "client_id", "client_secret", "client_id_issued_at", "client_secret_expires_at", "redirect_uris",
            "token_endpoint_auth_method", "grant_types", "response_types", "client_name", "scope"})
        kept["client_name"] = str(kept.get("client_name") or "")[:80]
        if not await asyncio.to_thread(store.save_client, str(client_info.client_id), kept):
            raise RegistrationError("invalid_client_metadata", "too many apps are waiting to sign in; try again tomorrow")

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if params.resource and urlsplit(params.resource).netloc.lower() != urlsplit(self.public_url).netloc.lower():
            raise AuthorizeError("invalid_request", "this sign-in is for a different server")
        request = await asyncio.to_thread(store.start_request, str(client.client_id), {
            "redirect_uri": str(params.redirect_uri), "explicit": params.redirect_uri_provided_explicitly,
            "challenge": params.code_challenge, "state": params.state or "", "resource": params.resource or ""})
        return f"{self.public_url}/connect?request={request}"

    async def load_authorization_code(self, client: OAuthClientInformationFull, authorization_code: str) -> Optional[AuthorizationCode]:
        row = await asyncio.to_thread(store.read_code, authorization_code)
        if row is None or row["client_id"] != client.client_id:
            # A code used twice ends the sign-in it belongs to (store.redeem_code decides whether it was used).
            await asyncio.to_thread(store.redeem_code, authorization_code, str(client.client_id))
            return None
        return AuthorizationCode(code=authorization_code, scopes=[SCOPE], expires_at=row["expires_at"], client_id=row["client_id"],
                                 code_challenge=row["challenge"], redirect_uri=AnyUrl(row["redirect_uri"]),
                                 redirect_uri_provided_explicitly=bool(row["explicit"]), resource=row.get("resource") or None)

    async def exchange_authorization_code(self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode) -> OAuthToken:
        return _token(await asyncio.to_thread(store.redeem_code, authorization_code.code, str(client.client_id)))

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> Optional[RefreshToken]:
        row = await asyncio.to_thread(store.read_refresh, refresh_token, str(client.client_id))
        return RefreshToken(token=refresh_token, client_id=row["client_id"], scopes=[SCOPE], expires_at=row["expires_at"]) if row else None

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        return _token(await asyncio.to_thread(store.rotate_refresh, refresh_token.token, str(client.client_id)))

    async def load_access_token(self, token: str) -> Optional[AccessToken]:
        who = await asyncio.to_thread(store.read_access, token)
        if who is None:
            return None
        return AccessToken(token=token, client_id=who["client_id"], scopes=[SCOPE], expires_at=who["expires_at"],
                           resource=who["resource"] or None, subject=str(who["key_id"]),
                           claims={k: who[k] for k in ("key_id", "label", "site_id", "site_slug", "app")})

    async def revoke_token(self, token: Any) -> None:
        await asyncio.to_thread(store.end_sign_in, token.token)


def _token(issued: Optional[Dict[str, Any]]) -> OAuthToken:
    if issued is None:
        raise TokenError("invalid_grant", "this sign-in is no longer valid; connect again")
    return OAuthToken(access_token=issued["access"], refresh_token=issued["refresh"], token_type="Bearer",
                      expires_in=issued["expires_in"], scope=SCOPE)


def back_to_app(row: Dict[str, Any], **params: Any) -> str:
    """The app's own address with the answer: `code`, or `error` when the owner said no."""
    return construct_redirect_uri(str(row["redirect_uri"]), **params, state=row.get("state") or None)
