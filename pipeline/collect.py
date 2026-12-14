"""Daily collect job: sources-mcp -> raw/{date}/ -> dedup -> triage.

Run locally:   python -m pipeline.collect            (in-process sources server)
Against Cloud: SOURCES_MCP_URL=https://.../mcp python -m pipeline.collect
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
from zoneinfo import ZoneInfo

from mcp.client.client import Client

from pipeline.seen import make_seen
from pipeline.storage import make_storage
from pipeline.triage import triage

log = logging.getLogger("collect")
TOOLS = {"hackernews": ("hn_top", {"limit": 40}),
         "tech_rss": ("rss_fetch", {"limit": 25}),
         "gov": ("gov_feeds", {"limit": 25})}


def _items(result) -> tuple[list[dict], list]:
    data = result.structured_content
    if data is None:  # tools returning a plain dict come back as JSON text
        data = json.loads(result.content[0].text) if result.content else {}
    if "items" in data:
        return data["items"], data.get("errors", [])
    return data.get("result", []), []


def _server():
    url = os.environ.get("SOURCES_MCP_URL")
    if url:
        return url
    from services.sources_mcp.server import mcp
    return mcp


def seen_free(items: list[dict]) -> list[dict]:
    """Drop duplicates within one batch only."""
    from pipeline.seen import fingerprint

    out, fps = [], set()
    for it in items:
        fp = fingerprint(it)
        if fp not in fps:
            fps.add(fp)
            out.append(it)
    return out


async def gather(server=None) -> dict[str, list[dict]]:
    out = {}
    async with Client(server or _server()) as c:
        for name, (tool, args) in TOOLS.items():
            try:
                r = await c.call_tool(tool, args)
                if r.is_error:
                    raise RuntimeError(str(r.content)[:200])
                items, errors = _items(r)
                for e in errors:
                    log.warning("feed failed: %s", e)
                out[name] = items
            except Exception as e:  # one source failing must not stop the run
                log.warning("source %s failed: %s", name, e)
                out[name] = []
    return out


def jsonl(rows: list[dict]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def append_jsonl(storage, key: str, rows: list[dict]) -> None:
    """Add rows to a day's file, so a second run on the same day never erases the first."""
    existing = storage.read_text(key) or ""
    storage.write_text(key, existing + jsonl(rows))


async def run(day: str | None = None, storage=None, seen=None, server=None, llm=None) -> dict:
    day = day or dt.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    storage = storage or make_storage()
    seen = seen or make_seen()

    by_source = await gather(server)
    for name, items in by_source.items():
        append_jsonl(storage, f"raw/{day}/{name}.jsonl", items)

    all_items = [i for items in by_source.values() for i in items]
    # COLLECT_IGNORE_SEEN=1 re-triages everything (one-off recovery runs).
    if os.environ.get("COLLECT_IGNORE_SEEN") == "1":
        fresh = seen_free(all_items)
    else:
        fresh = seen.filter_new(all_items)
    triaged = triage(fresh, llm=llm)
    append_jsonl(storage, f"raw/{day}/triage.jsonl", triaged)
    seen.mark(fresh)

    stats = {"day": day, "collected": len(all_items), "new": len(fresh),
             "kept": sum(1 for t in triaged if t["section"] != "skip" and t["score"] >= 5),
             "usage": getattr(triage, "last_usage", None)}
    storage.write_text(f"raw/{day}/run.json", json.dumps(stats))
    return stats


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(asyncio.run(run()), indent=2))
