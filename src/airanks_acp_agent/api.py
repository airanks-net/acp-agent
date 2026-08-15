"""Async AIR API client (httpx) — same contract every AIR client speaks.

Endpoints: GET /v1/domains/{host}, GET /v1/search?q=, GET /user (note: not
under /v1). See ../../../API-CONTRACT.md for the full contract this ports.
"""

from __future__ import annotations

import os
import re
from typing import Any, Optional
from urllib.parse import quote

import httpx

from .auth import ResolvedToken, resolve_token, should_attach_token

__version__ = "1.0.0"

DEFAULT_API_BASE = "https://airanks.net/api/v1"
TIMEOUT_SECONDS = 10.0
USER_AGENT = f"air-acp-agent/{__version__} (+https://airanks.net)"

# Contract: reject non-http(s), empty, localhost, bracketed IPv6, and IPv4 hosts;
# strip a leading www.; require an internal dot and no trailing dot.
_IPV4_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://", re.IGNORECASE)


class ApiError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None, retry_after: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


def normalize_hostname(raw_url: str) -> Optional[str]:
    """Mirrors node-cli's normalizeHostname / the API's HostnameNormalizer.

    Returns None for anything that isn't a plausible single hostname —
    including multi-word input, which is a search query, not a host.
    """
    raw = (raw_url or "").strip()
    if not raw or " " in raw:
        return None
    candidate = raw if _SCHEME_RE.match(raw) else f"https://{raw}"
    try:
        parsed = httpx.URL(candidate)
    except Exception:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    hostname = (parsed.host or "").lower()
    if not hostname or hostname == "localhost" or hostname.startswith("["):
        return None
    if _IPV4_RE.match(hostname):
        return None
    if hostname.startswith("www."):
        hostname = hostname[4:]
    if "." not in hostname or hostname.endswith("."):
        return None
    return hostname


class AirClient:
    """Async client for the AIR API — auth resolved the shared way."""

    def __init__(self, api_key: Optional[str] = None, api_base: Optional[str] = None) -> None:
        base = (api_base or os.environ.get("AIR_API_BASE") or DEFAULT_API_BASE).rstrip("/")
        self._api_base = base
        # Contract: user endpoint is the API base with a trailing /v1 removed, then /user.
        self._user_url = re.sub(r"/v1$", "", base) + "/user"
        self._resolved: ResolvedToken = (
            ResolvedToken(token=api_key, source="env") if api_key else resolve_token()
        )
        self._client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def domain(self, host: str) -> dict[str, Any]:
        """GET /v1/domains/{host}. Always 200s for a valid host; a never-seen
        host triggers server-side hydration, so data["ai_files"]["status"]
        == "pending" means "poll again", not an error."""
        return await self._get(f"{self._api_base}/domains/{quote(host, safe='')}")

    async def search(self, query: str) -> dict[str, Any]:
        """GET /v1/search?q= -> {"data": {"domains": [], "brands": [], "phrases": []}, "meta": {...}}."""
        return await self._get(f"{self._api_base}/search", params={"q": query})

    async def user(self) -> dict[str, Any]:
        """GET /user (not under /v1). Raises ApiError(401) if unauthenticated."""
        return await self._get(self._user_url)

    async def _get(self, url: str, params: Optional[dict[str, str]] = None) -> dict[str, Any]:
        headers = {"User-Agent": USER_AGENT}
        if should_attach_token(url, self._resolved):
            headers["Authorization"] = f"Bearer {self._resolved.token}"

        try:
            response = await self._client.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise ApiError(f"request failed: {exc}") from exc

        if response.status_code >= 400:
            try:
                body = response.json()
            except ValueError:
                body = {}
            # Server error envelope is {"error": {"message": ...}}; a 422 validation
            # failure ships {"message": ...} instead; generic status line last.
            message = (
                (body.get("error") or {}).get("message")
                or body.get("message")
                or f"API returned {response.status_code}"
            )
            retry_after = None
            if response.status_code == 429 and "Retry-After" in response.headers:
                try:
                    retry_after = int(response.headers["Retry-After"])
                except ValueError:
                    retry_after = None
            raise ApiError(message, response.status_code, retry_after)

        return response.json()
