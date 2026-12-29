"""Open the search index: a Qdrant server, or a folder that is read into this process.

The folder is for hosting without a server (ADR-030): 1,500 units are few enough to compare one
by one, so the app needs no second program. Only one process can open a folder at a time.
"""

from pathlib import Path

from qdrant_client import QdrantClient

from circulartrail.config import Settings


def make_client(settings: Settings) -> QdrantClient:
    if settings.qdrant_path:
        return QdrantClient(path=str(Path(settings.qdrant_path)))
    return QdrantClient(url=settings.qdrant_url, timeout=60)
