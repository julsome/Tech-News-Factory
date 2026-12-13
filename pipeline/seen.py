"""Dedup memory: URLs seen in the last 60 days. Local JSON file or Firestore.

SEEN_BACKEND=local|firestore
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

RETENTION_DAYS = 60


def fingerprint(item: dict) -> str:
    url = (item.get("url") or "").split("#")[0].rstrip("/").lower()
    url = url.removeprefix("https://").removeprefix("http://").removeprefix("www.")
    return hashlib.sha256((url or item.get("title", "")).encode()).hexdigest()[:32]


class LocalSeen:
    def __init__(self, path: str = ".data/seen.json", clock=time.time):
        self.path, self.clock = Path(path), clock
        self.data: dict[str, float] = json.loads(self.path.read_text()) if self.path.exists() else {}

    def filter_new(self, items: list[dict]) -> list[dict]:
        cutoff = self.clock() - RETENTION_DAYS * 86400
        self.data = {k: t for k, t in self.data.items() if t >= cutoff}
        out, batch = [], set()
        for it in items:
            fp = fingerprint(it)
            if fp in self.data or fp in batch:
                continue
            batch.add(fp)
            out.append(it)
        return out

    def mark(self, items: list[dict]) -> None:
        now = self.clock()
        for it in items:
            self.data[fingerprint(it)] = now
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data))


class FirestoreSeen:
    """Docs in `seen_urls` carry `expires_at`; a Firestore TTL policy removes them."""

    def __init__(self):
        from google.cloud import firestore

        self.db = firestore.Client()
        self.col = self.db.collection("seen_urls")

    def filter_new(self, items: list[dict]) -> list[dict]:
        fps = [fingerprint(i) for i in items]
        refs = [self.col.document(f) for f in dict.fromkeys(fps)]
        existing = {s.id for s in self.db.get_all(refs) if s.exists}
        out, batch = [], set()
        for it, fp in zip(items, fps):
            if fp in existing or fp in batch:
                continue
            batch.add(fp)
            out.append(it)
        return out

    def mark(self, items: list[dict]) -> None:
        import datetime as dt

        exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=RETENTION_DAYS)
        w = self.db.bulk_writer()
        for it in items:
            w.set(self.col.document(fingerprint(it)), {"url": it.get("url", ""), "expires_at": exp})
        w.close()


def make_seen():
    return FirestoreSeen() if os.environ.get("SEEN_BACKEND") == "firestore" else LocalSeen()
