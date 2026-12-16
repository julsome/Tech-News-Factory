import datetime as dt
import json

import httpx

from pipeline import send
from pipeline.storage import LocalStorage

DAY = dt.date(2026, 12, 18)


def client(sent):
    def h(req):
        sent.append(json.loads(req.content))
        assert req.headers["authorization"] == "Bearer test-key"
        return httpx.Response(200, json={"id": "msg_1"})
    return httpx.Client(transport=httpx.MockTransport(h))


def test_sends_issue_once(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setenv("RECIPIENT", "reader@example.com")
    s = LocalStorage(tmp_path)
    s.write_text("issues/2026-12-18/issue.md", "# Tech News Factory: week of December 18, 2026\n\nBody")
    s.write_text("issues/2026-12-18/issue.html", "<h1>Tech News Factory</h1>")
    sent = []
    r = send.run(DAY, issues=s, client=client(sent))
    assert r["status"] == "sent" and sent[0]["to"] == ["reader@example.com"]
    assert sent[0]["subject"] == "Tech News Factory: week of December 18, 2026"
    assert send.run(DAY, issues=s, client=client(sent))["status"] == "already sent"
    assert len(sent) == 1


def test_missing_issue_sends_note(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setenv("RECIPIENT", "reader@example.com")
    sent = []
    r = send.run(DAY, issues=LocalStorage(tmp_path), client=client(sent))
    assert r["status"] == "missing issue note sent" and "no issue" in sent[0]["subject"]
