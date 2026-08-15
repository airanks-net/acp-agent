"""Shared AIR auth resolution.

Identical across every AIR client — the node CLI, the rust CLI, the go CLI,
the PHP composer package, the ``airanks`` Python SDK, and this ACP agent —
so ``air login`` run in any one of them authenticates all the others: same
env var, same auth-file path, same file shape, same host-scoped attach rule.

Resolution order: ``AIR_API_KEY`` env > ``~/.config/air/auth.json`` > anonymous.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse


def auth_path() -> Path:
    return Path.home() / ".config" / "air" / "auth.json"


@dataclass(frozen=True)
class ResolvedToken:
    token: Optional[str]
    source: str  # "env" | "file" | "anonymous"
    host: Optional[str] = None
    user: Optional[dict] = None


def read_auth(path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    """Raw contents of ~/.config/air/auth.json, or None if missing / invalid JSON."""
    try:
        data = json.loads((path or auth_path()).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def resolve_token(
    env: Optional[dict[str, str]] = None, path: Optional[Path] = None
) -> ResolvedToken:
    env = env if env is not None else os.environ
    api_key = env.get("AIR_API_KEY")
    if api_key:
        return ResolvedToken(token=api_key, source="env")

    auth = read_auth(path)
    if auth and auth.get("token"):
        return ResolvedToken(
            token=auth["token"],
            source="file",
            host=auth.get("host"),
            user=auth.get("user"),
        )

    return ResolvedToken(token=None, source="anonymous")


def should_attach_token(url: str, resolved: ResolvedToken) -> bool:
    """A file-sourced token only rides to requests whose URL host equals the
    saved host; an env token is explicit intent and always attaches. Guards
    against a saved token leaking if AIR_API_BASE ever points somewhere
    other than where the user logged in.
    """
    if not resolved.token:
        return False
    if resolved.source != "file":
        return True
    return bool(resolved.host) and urlparse(url).hostname == resolved.host
