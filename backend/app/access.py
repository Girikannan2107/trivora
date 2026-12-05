"""The access-scoped repository layer. Every read of knowledge goes through here.

Visibility (decided in docs/DECISIONS.md):

=============  ===============================================================
private        the owner and managers
shared         the owner, the startup's founders and assigned mentors, managers
               (a hub-wide shared item — no startup — is open to mentors and managers)
programme      every signed-in user
=============  ===============================================================

The filter is a SQL ``WHERE`` clause built from the caller's scope, applied in the query that
loads documents, chunks and knowledge units — before retrieval, graph expansion, discovery
and any LLM call. Derived rows (memories, chunks, edges, discoveries, cemetery records) are
only returned when every row they come from is visible.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Set

from fastapi import HTTPException

from . import db

PRIVATE, SHARED, PROGRAMME = "private", "shared", "programme"
VISIBILITY = (PRIVATE, SHARED, PROGRAMME)
_RANK = {PRIVATE: 0, SHARED: 1, PROGRAMME: 2}


@dataclass(frozen=True)
class Scope:
    username: str
    role: str
    startups: tuple = field(default_factory=tuple)

    @property
    def all_access(self) -> bool:
        return self.role in ("manager", "admin")

    @property
    def key(self) -> str:
        """Cache key: two callers with the same key see exactly the same knowledge."""
        if self.all_access:
            return "all"
        return f"{self.role}:{self.username}:{','.join(sorted(self.startups))}"


def scope_of(user: Dict[str, Any]) -> Scope:
    return Scope(user["username"], user["role"], tuple(user.get("startups") or ()))


SYSTEM = Scope("system", "manager")


def most_restrictive(*levels: str) -> str:
    vals = [v for v in levels if v in _RANK]
    return min(vals, key=lambda v: _RANK[v]) if vals else PRIVATE


def visibility_clause(scope: Scope, table) -> Any:
    """WHERE clause for any table with ``visibility``, ``startup`` and ``owner`` columns."""
    if scope.all_access:
        return db.literal(True)
    c = table.c
    parts = [c.visibility == PROGRAMME, c.owner == scope.username]
    if scope.startups:
        parts.append(db.and_(c.visibility == SHARED, c.startup.in_(list(scope.startups))))
    if scope.role == "mentor":
        parts.append(db.and_(c.visibility == SHARED, c.startup.is_(None)))
    return db.or_(*parts)


def documents_clause(scope: Scope, ready_only: bool = True) -> Any:
    clause = visibility_clause(scope, db.documents)
    if ready_only:
        clause = db.and_(clause, db.documents.c.stage == "Ready")
    return clause


def visible_doc_ids(scope: Scope, ready_only: bool = True):
    """Sub-select of visible document ids, for use inside other queries."""
    return db.select(db.documents.c.id).where(documents_clause(scope, ready_only))


def visible_memory_ids(scope: Scope):
    return db.select(db.memories.c.id).where(db.memories.c.document_id.in_(visible_doc_ids(scope)))


# ---- reads -------------------------------------------------------------------

def documents(scope: Scope, ready_only: bool = False, where: Iterable[Any] = (), order_by=None,
              limit: Optional[int] = None, columns: Optional[List[Any]] = None) -> List[Dict[str, Any]]:
    stmt = db.select(*(columns or [db.documents])).where(documents_clause(scope, ready_only))
    for w in where:
        stmt = stmt.where(w)
    stmt = stmt.order_by(order_by if order_by is not None else db.documents.c.doc_date.desc())
    if limit:
        stmt = stmt.limit(limit)
    return db.rows(stmt)


def document(scope: Scope, doc_id: str, ready_only: bool = False) -> Dict[str, Any]:
    """One document, or 404 — the same answer whether it does not exist or is hidden."""
    d = db.one(db.select(db.documents).where(db.and_(db.documents.c.id == doc_id,
                                                     documents_clause(scope, ready_only))))
    if not d:
        raise HTTPException(404, "Not found.")
    return d


def chunks(scope: Scope, where: Iterable[Any] = (), columns: Optional[List[Any]] = None) -> List[Dict[str, Any]]:
    stmt = db.select(*(columns or [db.chunks])).where(db.chunks.c.document_id.in_(visible_doc_ids(scope)))
    for w in where:
        stmt = stmt.where(w)
    return db.rows(stmt.order_by(db.chunks.c.document_id, db.chunks.c.ord))


def chunk(scope: Scope, chunk_id: str) -> Dict[str, Any]:
    c = db.one(db.select(db.chunks).where(db.and_(db.chunks.c.id == chunk_id,
                                                  db.chunks.c.document_id.in_(visible_doc_ids(scope)))))
    if not c:
        raise HTTPException(404, "Not found.")
    return c


def memories(scope: Scope, where: Iterable[Any] = (), order_by=None, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    stmt = db.select(db.memories).where(db.memories.c.document_id.in_(visible_doc_ids(scope)))
    for w in where:
        stmt = stmt.where(w)
    stmt = stmt.order_by(order_by if order_by is not None else db.memories.c.valid_from)
    if limit:
        stmt = stmt.limit(limit)
    return db.rows(stmt)


def memory(scope: Scope, memory_id: str) -> Dict[str, Any]:
    m = db.one(db.select(db.memories).where(db.and_(db.memories.c.id == memory_id,
                                                    db.memories.c.document_id.in_(visible_doc_ids(scope)))))
    if not m:
        raise HTTPException(404, "Not found.")
    return m


def memory_id_set(scope: Scope) -> Set[str]:
    return {r["id"] for r in db.rows(visible_memory_ids(scope))}


def edges(scope: Scope, where: Iterable[Any] = ()) -> List[Dict[str, Any]]:
    """Edges whose both ends are visible (revived_as targets a cemetery record)."""
    vis = visible_memory_ids(scope)
    vis_cem = db.select(db.cemetery.c.id).where(cemetery_clause(scope))
    stmt = db.select(db.edges).where(db.and_(
        db.edges.c.source_id.in_(vis),
        db.or_(db.edges.c.target_id.in_(vis), db.and_(db.edges.c.relation == "revived_as",
                                                     db.edges.c.target_id.in_(vis_cem)))))
    for w in where:
        stmt = stmt.where(w)
    return db.rows(stmt.order_by(db.edges.c.created_at))


def cemetery_clause(scope: Scope, include_proposed: bool = False) -> Any:
    clause = visibility_clause(scope, db.cemetery)
    if not (scope.all_access and include_proposed):
        clause = db.and_(clause, db.cemetery.c.state == "published")
    return clause


def lessons_clause(scope: Scope) -> Any:
    if scope.all_access:
        return db.literal(True)
    published = db.and_(db.lessons.c.status == "published", visibility_clause(scope, db.lessons))
    return db.or_(published, db.lessons.c.owner == scope.username)


def startup_names(scope: Scope) -> List[str]:
    """Startups the caller may see listed (a startup is public; its documents are not)."""
    return [r["name"] for r in db.rows(db.select(db.startups.c.name).order_by(db.startups.c.name))]


def can_edit_document(scope: Scope, doc: Dict[str, Any]) -> bool:
    return scope.role == "manager" or doc["owner"] == scope.username


def visible_upload_choices(scope: Scope) -> List[str]:
    """Visibility levels a user may give a new document."""
    return list(VISIBILITY)
