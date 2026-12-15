"""Friday send job: email the stored issue through Resend.

If no issue is ready, it emails a short note saying so, so a quiet Friday never goes unexplained.
Env: ISSUES_URL, RESEND_API_KEY, RECIPIENT, optional SENDER (default Resend's test sender,
which can only deliver to the address that owns the Resend account).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
from zoneinfo import ZoneInfo

import httpx

from pipeline.storage import make_storage

log = logging.getLogger("send")
ET = ZoneInfo("America/New_York")
RESEND_URL = "https://api.resend.com/emails"


def send_email(client: httpx.Client, to: str, subject: str, html: str, text: str) -> str:
    r = client.post(RESEND_URL, headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"},
                    json={"from": os.environ.get("SENDER", "Tech News Factory <onboarding@resend.dev>"),
                          "to": [to], "subject": subject, "html": html, "text": text})
    r.raise_for_status()
    return r.json().get("id", "")


def run(day: dt.date | None = None, issues=None, client: httpx.Client | None = None) -> dict:
    day = day or dt.datetime.now(ET).date()
    issues = issues or make_storage(os.environ.get("ISSUES_URL"))
    to = os.environ["RECIPIENT"]
    week = day.isoformat()
    if issues.read_text(f"issues/{week}/sent.json"):
        return {"week": week, "status": "already sent"}

    md = issues.read_text(f"issues/{week}/issue.md")
    html = issues.read_text(f"issues/{week}/issue.html")
    client = client or httpx.Client(timeout=30)
    if md and html:
        title = md.splitlines()[0].lstrip("# ").strip() or "Tech News Factory"
        msg_id = send_email(client, to, title, html, md)
        status = "sent"
    else:
        note = (f"No Tech News Factory issue was ready for {day:%B %-d}. The Friday writer did not "
                "finish; check the write job's logs in Cloud Run or ask in the project thread.")
        msg_id = send_email(client, to, f"Tech News Factory: no issue this week ({day:%b %-d})",
                            f"<p>{note}</p>", note)
        status = "missing issue note sent"
    result = {"week": week, "status": status, "id": msg_id}
    issues.write_text(f"issues/{week}/sent.json", json.dumps(result))
    return result


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(run(), indent=2))
