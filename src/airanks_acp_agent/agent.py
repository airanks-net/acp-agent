"""airank agent logic: parse the caller's text, call the AIR API, answer.

A single word that parses as a hostname is a domain lookup (GET
/v1/domains/{host}, polled while ai_files.status == "pending", honoring 429
Retry-After). Anything else — multiple words, or a single word that isn't a
plausible hostname — is a search (GET /v1/search?q=), matching the CLI's
own fallback rule.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import AsyncGenerator

from .api import AirClient, ApiError, normalize_hostname

# Server caches a pending payload for 60s; polling faster just replays the
# cache. Overridable so tests/deployments can tune the budget.
POLL_SECONDS = float(os.environ.get("AIR_POLL_SECONDS", "20"))
POLL_BUDGET_SECONDS = float(os.environ.get("AIR_POLL_MAX_SECONDS", "180"))

HELP = (
    "Ask me for a site's AI rank: send a domain (e.g. `stripe.com`) for its AIR "
    "score, or a phrase (e.g. `payment processing`) to search domains, brands, "
    "and phrases tracked by AIR — the AI optimization ranking at https://airanks.net."
)


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _fmt_pct(p) -> str:
    if p is None:
        return "unranked"
    return f"{_ordinal(round(p * 100))} percentile"


def _fmt_ai_files(ai_files: dict) -> str:
    if not ai_files:
        return "no AI-file data"
    bits = []
    for key, label in (("llms_txt", "llms.txt"), ("ai_txt", "ai.txt"), ("robots_txt", "robots.txt")):
        bits.append(f"{label} {'✓' if ai_files.get(key) else '✗'}")
    agents = ai_files.get("robots_ai_agents") or {}
    if agents:
        blocked = [a for a, v in agents.items() if v == "blocked"]
        if blocked:
            bits.append(f"blocks: {', '.join(sorted(blocked))}")
        else:
            bits.append("no AI agents blocked")
    return ", ".join(bits)


def format_domain(host: str, payload: dict) -> str:
    data = payload.get("data", {})
    score = data.get("air_score")
    tracked = "tracked" if data.get("tracked") else "not yet tracked"
    lines = [
        f"**{host}** — AIR score {score}/10 ({_fmt_pct(data.get('percentile'))}), {tracked}.",
        f"{data.get('occurrences', 0)} citation occurrences across "
        f"{data.get('phrases_count', 0)} phrases and {data.get('brands_count', 0)} brands.",
        f"AI files: {_fmt_ai_files(data.get('ai_files') or {})}.",
    ]
    if data.get("summary"):
        lines.append(data["summary"])
    lines.append("Source: https://airanks.net — an AI optimization ranking (AIR).")
    return "\n".join(lines)


def format_search(query: str, payload: dict) -> str:
    data = payload.get("data", {})
    domains = data.get("domains") or []
    brands = data.get("brands") or []
    phrases = data.get("phrases") or []
    if not (domains or brands or phrases):
        return f"No AIR results for \"{query}\". Try a domain or a different phrase."
    lines = [f"AIR search results for \"{query}\":"]
    if domains:
        top = ", ".join(
            f"{d.get('hostname')} ({d.get('air_score')}/10)" for d in domains[:5]
        )
        lines.append(f"Domains: {top}")
    if brands:
        lines.append(f"Brands: {', '.join(b.get('name', str(b)) for b in brands[:5])}")
    if phrases:
        lines.append(f"Phrases: {', '.join(p.get('text', str(p)) for p in phrases[:5])}")
    return "\n".join(lines)


async def _lookup_domain(client: AirClient, host: str) -> AsyncGenerator[str, None]:
    deadline = time.monotonic() + POLL_BUDGET_SECONDS
    announced_pending = False
    while True:
        try:
            result = await client.domain(host)
        except ApiError as exc:
            if exc.status_code == 429:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    yield f"AIR is rate-limiting lookups for {host} and we're out of time — try again shortly."
                    return
                await asyncio.sleep(max(1.0, min(exc.retry_after or 30, remaining)))
                continue
            yield f"AIR lookup for {host} failed: {exc}"
            return

        pending = (result.get("data", {}).get("ai_files") or {}).get("status") == "pending"
        if not pending:
            yield format_domain(host, result)
            return

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            yield (
                f"{host} hasn't been scored yet — AIR just started gathering it "
                "(first-seen hydration usually takes 1-3 min). Ask again shortly."
            )
            return
        if not announced_pending:
            yield f"⏳ {host} is new to AIR — gathering its AI-file and citation data now, polling…"
            announced_pending = True
        await asyncio.sleep(min(POLL_SECONDS, remaining))


async def _search(client: AirClient, query: str) -> AsyncGenerator[str, None]:
    try:
        result = await client.search(query)
    except ApiError as exc:
        yield f"AIR search for \"{query}\" failed: {exc}"
        return
    yield format_search(query, result)


async def answer(text: str) -> AsyncGenerator[str, None]:
    """Parse `text` and yield one or more reply chunks (progress + final)."""
    text = (text or "").strip()
    if not text:
        yield HELP
        return

    host = None if " " in text else normalize_hostname(text)
    client = AirClient()
    try:
        if host:
            async for chunk in _lookup_domain(client, host):
                yield chunk
        else:
            async for chunk in _search(client, text):
                yield chunk
    finally:
        await client.aclose()
