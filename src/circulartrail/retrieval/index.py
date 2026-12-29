"""Write search units to Qdrant (Phase 2.3-2.5).

One point per unit, holding both vectors (dense + BM25) and the payload used for filtering.
The index is derived data: PostgreSQL stays the source of truth, so a rebuild drops the
collection and writes it again.
"""

from collections.abc import Sequence
from datetime import date

from qdrant_client import QdrantClient, models

from circulartrail.retrieval.bm25 import average_length, document_vector
from circulartrail.retrieval.embed import Embedder
from circulartrail.retrieval.units import SearchUnit

DENSE = "dense"
SPARSE = "bm25"
# Dates are stored as day numbers, so "in force on" is two integer comparisons.
OPEN_END = date.max.toordinal()
_BATCH = 128


def _payload(u: SearchUnit) -> dict[str, object]:
    return {
        "instrument_key": u.instrument_key,
        "path": u.path,
        "text": u.text,
        "context": u.search_text,  # with the parents' words: what the language model reads
        "links": list(u.links),
        "valid_from": u.valid_from.toordinal(),
        "valid_to": u.valid_to.toordinal() if u.valid_to else OPEN_END,
    }


def build_index(
    client: QdrantClient, collection: str, units: Sequence[SearchUnit], embedder: Embedder
) -> int:
    """Replace the collection with these units and return how many points it holds."""
    if not units:
        raise ValueError("no search units: run the ingest command first")
    if len({u.id for u in units}) != len(units):
        raise ValueError("two search units share an id; one would overwrite the other")

    # Embed before dropping: if this fails, the old index is still there.
    texts = [u.search_text for u in units]
    dense = embedder.documents(texts)
    avg_len = average_length(texts)

    if client.collection_exists(collection):
        client.delete_collection(collection)
    client.create_collection(
        collection,
        vectors_config={
            DENSE: models.VectorParams(size=embedder.dim, distance=models.Distance.COSINE)
        },
        sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    # Payload indexes before the data: Qdrant then builds its search graph with filters in mind.
    for name in ("valid_from", "valid_to"):
        client.create_payload_index(collection, name, models.PayloadSchemaType.INTEGER)
    for name in ("instrument_key", "path"):
        client.create_payload_index(collection, name, models.PayloadSchemaType.KEYWORD)

    points = []
    for unit, vector in zip(units, dense, strict=True):
        bm25 = document_vector(unit.search_text, avg_len)
        points.append(
            models.PointStruct(
                id=unit.id,
                vector={
                    DENSE: vector,
                    SPARSE: models.SparseVector(indices=bm25.indices, values=bm25.values),
                },
                payload=_payload(unit),
            )
        )
    for i in range(0, len(points), _BATCH):
        client.upsert(collection, points[i : i + _BATCH], wait=True)
    return client.count(collection, exact=True).count


def copy_index(source: QdrantClient, target: QdrantClient, collection: str) -> int:
    """Copy one collection as it is and return how many points arrived.

    Nothing is embedded again, so the hosted app searches exactly the index that was measured.
    """
    params = source.get_collection(collection).config.params
    if target.collection_exists(collection):
        target.delete_collection(collection)
    target.create_collection(
        collection,
        vectors_config=params.vectors,
        sparse_vectors_config=params.sparse_vectors,
    )
    offset = None
    while True:
        records, offset = source.scroll(
            collection, limit=_BATCH, offset=offset, with_payload=True, with_vectors=True
        )
        points = [
            models.PointStruct(id=r.id, vector=r.vector or {}, payload=r.payload) for r in records
        ]
        if points:
            target.upsert(collection, points, wait=True)
        if offset is None:
            break
    expected = source.count(collection, exact=True).count
    arrived = target.count(collection, exact=True).count
    if arrived != expected:
        raise RuntimeError(f"only {arrived} of {expected} points were copied")
    return arrived
