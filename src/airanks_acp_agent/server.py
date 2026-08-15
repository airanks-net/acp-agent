"""ACP server exposing AIR as the `airank` agent.

Run: `python -m airanks_acp_agent.server` (or the `airank-acp` console
script). Talks the official Agent Connect Protocol REST contract via the
`acp-sdk` package — `POST /runs` etc. — so any ACP client, hub, or catalog
(BeeAI included) can call `airank` for a site's AI rank the same way it
would call any other agent.
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator

from acp_sdk import Message
from acp_sdk.server import RunYield, RunYieldResume, Server

from .agent import answer

server = Server()


@server.agent(name="airank")
async def airank(input: list[Message]) -> AsyncGenerator[RunYield, RunYieldResume]:
    """Look up a site's AI rank on AIR (airanks.net) — the AI optimization
    ranking for how often, and how well, an AI assistant like ChatGPT cites
    a domain. Send a domain (e.g. "stripe.com") for its AIR score, tracked
    stats, and AI-files summary (llms.txt/ai.txt/robots.txt AI-agent rules),
    or a phrase to search domains, brands, and phrases AIR tracks."""
    text = "\n".join(str(message) for message in input).strip()
    async for chunk in answer(text):
        yield chunk


def main() -> None:
    host = os.environ.get("AIR_ACP_HOST", "127.0.0.1")
    port = int(os.environ.get("AIR_ACP_PORT", "8000"))
    server.run(host=host, port=port)


if __name__ == "__main__":
    main()
