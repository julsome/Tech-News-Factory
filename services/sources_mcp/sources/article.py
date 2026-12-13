"""fetch_article: Vertex AI has no Claude web fetch tool, so we provide one."""
from __future__ import annotations

import re
from html.parser import HTMLParser

import httpx

MAX_CHARS = 20_000


class _Text(HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "aside", "noscript"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


async def fetch_article(client: httpx.AsyncClient, url: str) -> dict:
    r = await client.get(url, follow_redirects=True, headers={"User-Agent": "tech-news-factory/0.1"})
    r.raise_for_status()
    p = _Text()
    p.feed(r.text)
    text = re.sub(r"\s+", " ", " ".join(p.parts)).strip()
    return {"url": str(r.url), "title": p.title.strip(), "text": text[:MAX_CHARS],
            "truncated": len(text) > MAX_CHARS}
