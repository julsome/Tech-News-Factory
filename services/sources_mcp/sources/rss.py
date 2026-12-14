"""RSS and Atom feeds."""
from __future__ import annotations

import calendar

import feedparser
import httpx


async def rss_fetch(client: httpx.AsyncClient, url: str, name: str, limit: int = 25) -> list[dict]:
    r = await client.get(url, follow_redirects=True)
    r.raise_for_status()
    feed = feedparser.parse(r.content)
    out = []
    for e in feed.entries[:limit]:
        ts = e.get("published_parsed") or e.get("updated_parsed")
        out.append({
            "source": name,
            "id": e.get("id") or e.get("link", ""),
            "title": e.get("title", ""),
            "url": e.get("link", ""),
            "summary": (e.get("summary") or "")[:1000],
            "published": calendar.timegm(ts) if ts else None,
        })
    return out
