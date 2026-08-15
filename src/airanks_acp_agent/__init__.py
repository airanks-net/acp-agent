"""airanks-acp-agent — an ACP (Agent Connect Protocol) server exposing AIR
(airanks.net) as the `airank` agent: AI optimization rankings for any site,
callable by any ACP client, hub, or catalog. See https://airanks.net.
"""

from .agent import answer
from .server import airank, server

__all__ = ["answer", "airank", "server"]
__version__ = "1.0.0"
