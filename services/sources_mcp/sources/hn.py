"""Hacker News via the official Firebase API."""
from __future__ import annotations

import asyncio

import httpx

HN_API = "https://hacker-news.firebaseio.com/v0"


async def hn_top(client: httpx.AsyncClient, limit: int = 30) -> list[dict]:
    ids = (await client.get(f"{HN_API}/topstories.json")).json()[:limit]

    async def item(i: int) -> dict | None:
        r = await client.get(f"{HN_API}/item/{i}.json")
        d = r.json() or {}
        if d.get("type") != "story":
            return None
        return {
            "source": "hackernews",
            "id": str(d["id"]),
            "title": d.get("title", ""),
            "url": d.get("url") or f"https://news.ycombinator.com/item?id={d['id']}",
            "discussion_url": f"https://news.ycombinator.com/item?id={d['id']}",
            "score": d.get("score", 0),
            "comments": d.get("descendants", 0),
            "published": d.get("time"),
        }

    results = await asyncio.gather(*(item(i) for i in ids))
    return [r for r in results if r]
