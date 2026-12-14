"""Fetch cache with TTL.

Two backends behind one interface so the pipeline stays cloud agnostic:
- MemoryCache: local runs and tests.
- FirestoreCache: Google Cloud. Documents carry an `expires_at` field that a
  Firestore TTL policy deletes; reads also check expiry, since TTL deletion
  can lag by up to a day.
Pick with CACHE_BACKEND=memory|firestore.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Protocol


def cache_key(source: str, url: str, query: str = "") -> str:
    raw = f"{source}|{url}|{query}"
    return hashlib.sha256(raw.encode()).hexdigest()


class Cache(Protocol):
    def get(self, key: str) -> Any | None: ...
    def set(self, key: str, value: Any, ttl_seconds: int) -> None: ...


class MemoryCache:
    def __init__(self, clock=time.time):
        self._store: dict[str, tuple[float, str]] = {}
        self._clock = clock

    def get(self, key: str) -> Any | None:
        hit = self._store.get(key)
        if not hit:
            return None
        expires_at, payload = hit
        if expires_at < self._clock():
            self._store.pop(key, None)
            return None
        return json.loads(payload)

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        self._store[key] = (self._clock() + ttl_seconds, json.dumps(value))


class FirestoreCache:
    def __init__(self, collection: str = "fetch_cache"):
        from google.cloud import firestore  # optional dependency

        self._col = firestore.Client().collection(collection)

    def get(self, key: str) -> Any | None:
        import datetime as dt

        snap = self._col.document(key).get()
        if not snap.exists:
            return None
        data = snap.to_dict()
        if data["expires_at"] < dt.datetime.now(dt.timezone.utc):
            return None
        return json.loads(data["payload"])

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        import datetime as dt

        expires = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=ttl_seconds)
        self._col.document(key).set({"payload": json.dumps(value), "expires_at": expires})


def make_cache() -> Cache:
    backend = os.environ.get("CACHE_BACKEND", "memory")
    if backend == "firestore":
        return FirestoreCache()
    return MemoryCache()
