"""Object storage behind one small interface: local folder or Cloud Storage.

STORAGE_URL=file:///path  (default ./.data)   or   STORAGE_URL=gs://bucket
"""
from __future__ import annotations

import os
from pathlib import Path


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)

    def write_text(self, key: str, text: str) -> None:
        p = self.root / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def read_text(self, key: str) -> str | None:
        p = self.root / key
        return p.read_text() if p.exists() else None

    def list(self, prefix: str) -> list[str]:
        base = self.root
        return sorted(str(p.relative_to(base)) for p in base.glob(f"{prefix}**/*") if p.is_file())


class GCSStorage:
    def __init__(self, bucket: str):
        from google.cloud import storage  # optional dependency

        self.bucket = storage.Client().bucket(bucket)

    def write_text(self, key: str, text: str) -> None:
        self.bucket.blob(key).upload_from_string(text, content_type="application/json")

    def read_text(self, key: str) -> str | None:
        b = self.bucket.blob(key)
        return b.download_as_text() if b.exists() else None

    def list(self, prefix: str) -> list[str]:
        return sorted(b.name for b in self.bucket.list_blobs(prefix=prefix))


def make_storage(url: str | None = None):
    url = url or os.environ.get("STORAGE_URL", "file://.data")
    if url.startswith("gs://"):
        return GCSStorage(url.removeprefix("gs://").rstrip("/"))
    return LocalStorage(url.removeprefix("file://"))
