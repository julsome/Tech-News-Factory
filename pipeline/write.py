"""Friday write job: a week of triaged items -> one briefing issue.

Steps: gather -> research (read full articles) -> draft (Claude Sonnet) ->
check (second pass) -> store issues/{week}/issue.md, issue.html, sources.json.

Run:  GCP_PROJECT=... STORAGE_URL=gs://...-raw ISSUES_URL=gs://...-issues python -m pipeline.write
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
import re
from collections import defaultdict
from zoneinfo import ZoneInfo

from pipeline.storage import make_storage

log = logging.getLogger("write")
ET = ZoneInfo("America/New_York")
MAX_ITEMS = 150          # cap on what the writer reads (the main cost lever)
MAX_ARTICLES = 25        # full articles fetched for the top stories
ARTICLE_CHARS = 6000
PER_SECTION = {"market_moves": 40, "modernization_gov": 30, "industry_temperature": 20,
               "dev_tools": 20, "humans_in_loop": 12, "work_smarter": 12, "try_this_week": 16}

SYSTEM = """You write "Tech News Factory", a weekly briefing for one reader: a technology VP/CTO who
works on portfolio rationalization and modernization, especially secure data and government
systems, wants to spend less time at a desk, and is on a continuous learning journey.

Write in plain, direct English. Short paragraphs. No hype. Every factual claim must link to its
source with a Markdown link taken from the provided items; never invent a URL. If the material
for a section is thin, say so in one line rather than padding.

Cite sources inline as Markdown links whose text is a few words, e.g. ([FedScoop](https://...)).
Do not use numbered citations like [3]. No diagrams, ASCII art or code blocks.

Use exactly these sections, as level-2 headings, in this order:
## The week in one page
Five numbered items: what happened and why it matters to this reader.
## Industry temperature
Hiring, layoffs, funding, sentiment; what people fear or are excited about.
## Market moves by player
Subsections (###) for Cloud providers, Model providers, Software vendors, Integrators and
implementers, Hardware and infrastructure. Skip a subsection with nothing notable.
## Modernization and secure government systems
Portfolio rationalization, legacy modernization, FedRAMP/CMMC/IL5, agency programs and awards.
## Developer tools and automation
What developers are adopting or dropping, and why.
## Humans in the loop
Where review, approval and trust bottlenecks sit, and how teams handle them.
## Work smarter, away from the desk
Tools and habits for getting more done with less desk time.
## Try this week
Two or three hands-on links. For each: what it is, a 15-minute starter task, and an offer:
"Want to prototype this together? Reply in the project thread."
## What to learn next
Direct advice: one skill, one read, one conversation to have, tied to this week's news and
building on the learning log (avoid repeating recent recommendations).

Length: about 7,000 to 10,000 words. Start with a level-1 title line:
"# Tech News Factory: week of <date>". End with a "## Sources" list is NOT needed; links inline are enough."""

CHECK = """You are the fact-checker for the briefing below. Compare every claim with the source
items provided. Fix any claim the sources do not support, remove any link that is not in the
source list, and keep everything else word for word. Return the full corrected briefing in
Markdown and nothing else."""


def week_days(friday: dt.date) -> list[str]:
    return [(friday - dt.timedelta(days=i)).isoformat() for i in range(7)]


def gather(storage, friday: dt.date) -> list[dict]:
    rows = []
    for day in week_days(friday):
        text = storage.read_text(f"raw/{day}/triage.jsonl")
        if text:
            rows += [json.loads(l) for l in text.splitlines() if l.strip()]
    by_section = defaultdict(list)
    seen_urls = set()
    for r in rows:
        if r.get("url") in seen_urls:
            continue
        seen_urls.add(r.get("url"))
        if r.get("section") not in (None, "skip"):
            by_section[r["section"]].append(r)
    picked = []
    for section, items in by_section.items():
        items.sort(key=lambda r: (r.get("score", 0), r.get("comments") or 0), reverse=True)
        picked += items[:PER_SECTION.get(section, 10)]
    picked.sort(key=lambda r: r.get("score", 0), reverse=True)
    return picked[:MAX_ITEMS]


async def research(items: list[dict], server=None) -> dict[str, str]:
    """Fetch full text for the top stories through sources-mcp (cached)."""
    from mcp.client.client import Client

    if server is None:
        url = os.environ.get("SOURCES_MCP_URL")
        if url:
            server = url
        else:
            from services.sources_mcp.server import mcp as server
    texts: dict[str, str] = {}
    targets = [i["url"] for i in items if i.get("url", "").startswith("http")][:MAX_ARTICLES]
    async with Client(server) as c:
        for url in targets:
            try:
                r = await c.call_tool("fetch_article", {"url": url})
                data = r.structured_content or json.loads(r.content[0].text)
                texts[url] = (data.get("text") or "")[:ARTICLE_CHARS]
            except Exception as e:
                log.warning("fetch failed %s: %s", url, e)
    return texts


def source_block(items: list[dict], texts: dict[str, str]) -> str:
    lines = []
    for n, i in enumerate(items, 1):
        lines.append(json.dumps({
            "n": n, "section": i.get("section"), "player": i.get("player"), "score": i.get("score"),
            "title": i.get("title"), "url": i.get("url"), "source": i.get("source"),
            "summary": i.get("summary"), "full_text": texts.get(i.get("url", ""), ""),
        }, ensure_ascii=False))
    return "\n".join(lines)


def draft_and_check(items, texts, learning_log, friday, llm=None):
    if llm is None:
        from pipeline.llm import make_llm
        llm = make_llm()
    sources = source_block(items, texts)
    user = (f"Week ending {friday.isoformat()}.\n\nLearning log (most recent last):\n"
            f"{json.dumps(learning_log[-12:], ensure_ascii=False)}\n\nSource items, one JSON per line:\n"
            f"{sources}")
    web = os.environ.get("WRITER_WEB_SEARCH", "1") == "1"
    draft, u1 = llm.write(SYSTEM, user, "smart", web_search=web)
    final, u2 = llm.write(CHECK, f"Source items:\n{sources}\n\nBriefing:\n{draft}", "smart")
    return final, [u1, u2]


SECTIONS = ["The week in one page", "Industry temperature", "Market moves by player",
            "Modernization and secure government systems", "Developer tools and automation",
            "Humans in the loop", "Work smarter, away from the desk", "Try this week", "What to learn next"]


def link_citations(md: str, items: list[dict]) -> str:
    """Turn leftover numbered citations like [3] or [3, 16] into links to source n."""
    def repl(m):
        links = []
        for n in re.split(r",\s*", m.group(1)):
            i = int(n)
            if 1 <= i <= len(items) and items[i - 1].get("url"):
                links.append(f"[{i}]({items[i - 1]['url']})")
        return "(" + ", ".join(links) + ")" if links else m.group(0)
    return re.sub(r"(?<![\]!(])\[(\d+(?:,\s*\d+)*)\](?![(:])", repl, md)


def missing_sections(md: str) -> list[str]:
    return [s for s in SECTIONS if f"## {s}" not in md]


def to_html(md: str) -> str:
    import markdown

    body = markdown.markdown(md, extensions=["extra", "sane_lists"])
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Tech News Factory</title>"
            "<style>body{font:17px/1.6 Georgia,serif;max-width:720px;margin:2em auto;padding:0 1em;color:#222}"
            "h1,h2,h3{font-family:Helvetica,Arial,sans-serif}h2{border-top:1px solid #ddd;padding-top:1em}"
            "a{color:#0b57d0}</style></head><body>" + body + "</body></html>")


def extract_learning(md: str) -> str:
    part = md.split("## What to learn next", 1)
    return part[1].split("\n## ", 1)[0].strip()[:1500] if len(part) == 2 else ""


async def run(friday: dt.date | None = None, raw=None, issues=None, server=None, llm=None) -> dict:
    friday = friday or dt.datetime.now(ET).date()
    raw = raw or make_storage()
    issues = issues or make_storage(os.environ.get("ISSUES_URL"))
    items = gather(raw, friday)
    if not items:
        raise RuntimeError(f"no triaged items for week ending {friday}")
    texts = await research(items, server)
    log_text = issues.read_text("state/learning_log.json")
    learning_log = json.loads(log_text) if log_text else []

    md, usage = draft_and_check(items, texts, learning_log, friday, llm=llm)
    md = link_citations(md, items)
    missing = missing_sections(md)
    if missing:
        log.warning("issue is missing sections: %s", missing)
    week = friday.isoformat()
    issues.write_text(f"issues/{week}/issue.md", md)
    issues.write_text(f"issues/{week}/issue.html", to_html(md))
    issues.write_text(f"issues/{week}/sources.json", json.dumps(items, ensure_ascii=False))
    learning_log.append({"week": week, "advice": extract_learning(md)})
    issues.write_text("state/learning_log.json", json.dumps(learning_log, ensure_ascii=False))
    stats = {"week": week, "items": len(items), "articles": len(texts),
             "words": len(md.split()), "missing_sections": missing, "usage": usage}
    issues.write_text(f"issues/{week}/run.json", json.dumps(stats))
    return stats


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(asyncio.run(run()), indent=2, default=str))
