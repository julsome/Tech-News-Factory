import httpx

from services.sources_mcp.cache import MemoryCache, cache_key
from services.sources_mcp.sources.article import fetch_article
from services.sources_mcp.sources.hn import hn_top
from services.sources_mcp.sources.rss import rss_fetch

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Agency moves to FedRAMP High</title><link>https://ex.gov/a</link>
<guid>a1</guid><pubDate>Fri, 11 Dec 2026 10:00:00 GMT</pubDate><description>Summary</description></item>
</channel></rss>"""


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_hn_top_keeps_stories_only():
    def h(req):
        p = req.url.path
        if p.endswith("topstories.json"):
            return httpx.Response(200, json=[1, 2])
        if p.endswith("1.json"):
            return httpx.Response(200, json={"id": 1, "type": "story", "title": "T", "url": "https://x", "score": 9, "descendants": 3, "time": 5})
        return httpx.Response(200, json={"id": 2, "type": "job"})
    async with client(h) as c:
        items = await hn_top(c, 2)
    assert [i["id"] for i in items] == ["1"]
    assert items[0]["comments"] == 3


async def test_rss_parses_items():
    async with client(lambda r: httpx.Response(200, content=RSS)) as c:
        items = await rss_fetch(c, "https://ex.gov/feed", "Gov")
    assert items[0]["title"] == "Agency moves to FedRAMP High"
    assert items[0]["source"] == "Gov" and items[0]["published"]


async def test_fetch_article_strips_chrome():
    html = "<html><title>Hi</title><nav>menu</nav><script>x()</script><p>Body  text</p></html>"
    async with client(lambda r: httpx.Response(200, text=html)) as c:
        a = await fetch_article(c, "https://ex.com/p")
    assert a["title"] == "Hi" and a["text"] == "Body text"


def test_memory_cache_expires():
    now = [1000.0]
    c = MemoryCache(clock=lambda: now[0])
    k = cache_key("rss", "u")
    c.set(k, {"a": 1}, ttl_seconds=10)
    assert c.get(k) == {"a": 1}
    now[0] += 11
    assert c.get(k) is None
