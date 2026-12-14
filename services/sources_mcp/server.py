"""sources-mcp: news, government and developer sources behind one MCP server.

Runs as stateless streamable HTTP with plain JSON responses (no SSE), so it
can sit behind Google API Gateway or any plain HTTP proxy.
Every outside fetch goes through the TTL cache first.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
from mcp.server.mcpserver import MCPServer

from services.sources_mcp.cache import cache_key, make_cache
from services.sources_mcp.sources.article import fetch_article as _fetch_article
from services.sources_mcp.sources.hn import hn_top as _hn_top
from services.sources_mcp.sources.rss import rss_fetch as _rss_fetch

FEEDS_PATH = Path(os.environ.get("FEEDS_PATH", Path(__file__).parents[2] / "config" / "feeds.json"))
TTL_LIST = 6 * 3600       # lists change through the day
TTL_ARTICLE = 24 * 3600   # article bodies rarely change

mcp = MCPServer("sources-mcp", instructions="Tech news sources with a shared fetch cache.")
cache = make_cache()


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20)


async def _cached(source: str, url: str, query: str, ttl: int, fn):
    key = cache_key(source, url, query)
    hit = cache.get(key)
    if hit is not None:
        return hit
    value = await fn()
    cache.set(key, value, ttl)
    return value


def _feeds(group: str) -> list[dict]:
    return json.loads(FEEDS_PATH.read_text())[group]


@mcp.tool()
async def hn_top(limit: int = 30) -> list[dict]:
    """Top Hacker News stories with score and comment counts."""
    async def go():
        async with _client() as c:
            return await _hn_top(c, limit)
    return await _cached("hackernews", "topstories", str(limit), TTL_LIST, go)


async def _feed_group(group: str, limit: int) -> dict:
    items, errors = [], []
    async with _client() as c:
        for f in _feeds(group):
            try:
                async def go(f=f):
                    return await _rss_fetch(c, f["url"], f["name"], limit)
                items += await _cached("rss", f["url"], str(limit), TTL_LIST, go)
            except Exception as e:  # one bad feed must not stop collection
                errors.append({"feed": f["name"], "error": str(e)[:200]})
    return {"items": items, "errors": errors}


@mcp.tool()
async def rss_fetch(limit: int = 25) -> dict:
    """Latest items from the configured tech press feeds. Failed feeds are listed in `errors`."""
    return await _feed_group("tech", limit)


@mcp.tool()
async def gov_feeds(limit: int = 25) -> dict:
    """Latest government and public-sector tech items (CISA, FedScoop, ...)."""
    return await _feed_group("gov", limit)


@mcp.tool()
async def fetch_article(url: str) -> dict:
    """Fetch a web page and return its readable text (max 20,000 characters)."""
    async def go():
        async with _client() as c:
            return await _fetch_article(c, url)
    return await _cached("article", url, "", TTL_ARTICLE, go)


def app():
    return mcp.streamable_http_app(stateless_http=True, json_response=True, host="0.0.0.0")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
