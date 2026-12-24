"""Client-held verification state: one trusted MMR root, chunk count and cell histogram per ingested document.

The store lives with the client service (SQLite under storage_data/), never in the vector engine. Its size grows
with the number of documents, not chunks. It lets the client (1) check proofs against a root it recorded itself,
(2) notice omitted chunks and cells, and (3) reject copied or relabelled records.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from mmr.proof import TwoTierInclusionProof, verify_two_tier_proof

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "storage_data", "trusted_roots.db")


@dataclass
class TrustedDocument:
    cloud_root: str
    chunk_count: int
    cells: Dict[int, int]


@dataclass
class ResponseAudit:
    integrity_ok: bool = True
    reason: str = ""
    missing_chunks: int = 0
    incomplete_cells: List[int] = field(default_factory=list)
    populated_cells: List[int] = field(default_factory=list)


class TrustedStore:
    _conn: Optional[sqlite3.Connection] = None
    _path: Optional[str] = None
    _lock = threading.RLock()

    @classmethod
    def _db(cls) -> sqlite3.Connection:
        # An in-memory vector engine loses its points on restart, so its trusted state must not outlive it.
        from database.qdrant_client import QdrantClientManager
        path = ":memory:" if QdrantClientManager._mode == "memory" else DB_PATH
        if cls._conn is None or cls._path != path:
            if cls._conn is not None:
                cls._conn.close()
            if path != ":memory:":
                os.makedirs(os.path.dirname(path), exist_ok=True)
            cls._conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
            cls._conn.execute(
                "CREATE TABLE IF NOT EXISTS trusted_roots (collection TEXT, user_id TEXT, doc_id TEXT, "
                "cloud_root TEXT NOT NULL, chunk_count INTEGER NOT NULL, cells TEXT NOT NULL, "
                "PRIMARY KEY (collection, user_id, doc_id))"
            )
            cls._path = path
        return cls._conn

    @classmethod
    def record(cls, collection: str, user_id: str, doc_id: str, cloud_root: str, cluster_ids: List[Any]) -> None:
        cells = Counter(int(c) for c in cluster_ids)
        with cls._lock, cls._db() as db:
            db.execute(
                "INSERT OR REPLACE INTO trusted_roots VALUES (?, ?, ?, ?, ?, ?)",
                (collection, user_id, doc_id, cloud_root, len(cluster_ids), json.dumps(cells)),
            )

    @classmethod
    def remove(cls, collection: str, doc_id: Optional[str] = None) -> None:
        with cls._lock, cls._db() as db:
            if doc_id is None:
                db.execute("DELETE FROM trusted_roots WHERE collection = ?", (collection,))
            else:
                db.execute("DELETE FROM trusted_roots WHERE collection = ? AND doc_id = ?", (collection, doc_id))

    @classmethod
    def documents(cls, collection: str) -> Dict[Tuple[str, str], TrustedDocument]:
        with cls._lock:
            rows = cls._db().execute(
                "SELECT user_id, doc_id, cloud_root, chunk_count, cells FROM trusted_roots WHERE collection = ?",
                (collection,),
            ).fetchall()
        return {
            (u, d): TrustedDocument(root, n, {int(k): v for k, v in json.loads(cells).items()})
            for u, d, root, n, cells in rows
        }

    @classmethod
    def audit(cls, collection: str, docs: List[Dict[str, Any]]) -> ResponseAudit:
        """Check a full-collection response against the client-held state."""
        trusted = cls.documents(collection)
        seen: Dict[Tuple[str, str], set] = {}
        returned_cells: Counter = Counter()

        for doc in docs:
            if not doc.get("proof_path"):
                return ResponseAudit(False, f"chunk '{doc.get('chunk_id')}' has no inclusion proof")
            try:
                proof = TwoTierInclusionProof.model_validate(doc["proof_path"])
            except Exception:
                return ResponseAudit(False, f"chunk '{doc.get('chunk_id')}' has a malformed proof")
            key = (proof.user_id, proof.doc_id)
            if key not in trusted:
                return ResponseAudit(False, f"document '{proof.doc_id}' has no client-held root")
            if not verify_two_tier_proof(proof, expected_cloud_root=trusted[key].cloud_root):
                return ResponseAudit(False, f"proof of chunk '{proof.chunk_id}' does not match the client-held root")
            for name in ("chunk_id", "doc_id", "user_id", "org_id", "chunk_index", "chunk_hash"):
                if doc.get(name) != getattr(proof, name):
                    return ResponseAudit(False, f"{name} of the returned point differs from its proof")
            ids = seen.setdefault(key, set())
            if proof.chunk_id in ids:
                return ResponseAudit(False, f"chunk '{proof.chunk_id}' was returned twice")
            ids.add(proof.chunk_id)
            returned_cells[int(doc.get("cluster_id", -1))] += 1

        expected_cells: Counter = Counter()
        for d in trusted.values():
            expected_cells.update(d.cells)
        return ResponseAudit(
            missing_chunks=sum(d.chunk_count - len(seen.get(k, ())) for k, d in trusted.items()),
            incomplete_cells=sorted(c for c, n in expected_cells.items() if returned_cells[c] != n),
            populated_cells=sorted(expected_cells),
        )
