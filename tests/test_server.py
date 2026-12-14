"""End-to-end: speak MCP over HTTP to the real app, with outside calls stubbed."""
import httpx

import services.sources_mcp.server as srv

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


async def rpc(c, method, params, id_=1):
    r = await c.post("/mcp", json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params}, headers=HEADERS)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/json")  # no SSE
    return r.json()


async def test_list_and_call_tools_over_http(monkeypatch):
    calls = []

    async def fake_hn(client, limit):
        calls.append(limit)
        return [{"source": "hackernews", "id": "1", "title": "T"}]

    monkeypatch.setattr(srv, "_hn_top", fake_hn)
    app = srv.app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            await rpc(c, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "t", "version": "0"}})
            tools = await rpc(c, "tools/list", {}, 2)
            names = {t["name"] for t in tools["result"]["tools"]}
            assert names == {"hn_top", "rss_fetch", "gov_feeds", "fetch_article"}
            for i in range(2):  # second call must be served from cache
                res = await rpc(c, "tools/call", {"name": "hn_top", "arguments": {"limit": 7}}, 3 + i)
                assert "T" in str(res["result"])
    assert calls == [7]
