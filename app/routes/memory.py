from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.config import settings
from app.database import get_db
from app.memory import (
    _content_hash,
    _create_embedding,
    cleanup_expired_memories,
    get_or_create_session,
    search_memory_entries,
    store_long_term_memory,
)
from app.models import Agent, MemoryEntry, MemorySession

router = APIRouter(prefix="/v1/memory", tags=["memory"])


class MemoryCreate(BaseModel):
    agent_id: str
    content: str = Field(min_length=1, max_length=10000)
    scope: str = Field(default="long_term", pattern="^(session|long_term)$")
    session_id: str | None = Field(default=None, max_length=128)


class MemoryUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)


def _tenant_agent(db: Session, tenant_id: str, agent_id: str) -> Agent:
    agent = db.query(Agent).filter(
        Agent.id == agent_id,
        Agent.tenant_id == tenant_id,
    ).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


def _entry_response(entry: MemoryEntry, session_name: str | None = None) -> dict:
    return {
        "id": entry.id,
        "agent_id": entry.agent_id,
        "scope": entry.scope,
        "role": entry.role,
        "content": entry.content,
        "session_id": session_name,
        "expires_at": entry.expires_at,
        "created_at": entry.created_at,
        "access_count": entry.access_count,
    }


@router.post("")
def create_memory(
    payload: MemoryCreate,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    tenant = get_tenant(db, authorization)
    agent = _tenant_agent(db, tenant.id, payload.agent_id)
    cleanup_expired_memories(db, tenant.id, agent.id)

    session = None
    if payload.scope == "session":
        if not payload.session_id:
            raise HTTPException(status_code=400, detail="session_id is required for session memory")
        session = get_or_create_session(db, tenant.id, agent.id, payload.session_id)
        entry = MemoryEntry(
            tenant_id=tenant.id,
            agent_id=agent.id,
            memory_session_id=session.id,
            scope="session",
            role="user",
            content=payload.content,
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
    else:
        entry = store_long_term_memory(
            db, tenant.id, agent.id, payload.content, agent.model
        )
    return _entry_response(entry, payload.session_id)


@router.get("")
def list_memory(
    agent_id: str,
    scope: str | None = None,
    q: str | None = Query(default=None, min_length=1, max_length=1000),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    tenant = get_tenant(db, authorization)
    if scope not in (None, "session", "long_term"):
        raise HTTPException(status_code=400, detail="Invalid memory scope")
    total, entries, search_type = search_memory_entries(
        db, tenant.id, agent_id, scope, q, offset, limit
    )
    session_ids = {entry.memory_session_id for entry in entries if entry.memory_session_id}
    sessions = {}
    if session_ids:
        sessions = {
            session.id: session.external_session_id
            for session in db.query(MemorySession).filter(
                MemorySession.tenant_id == tenant.id,
                MemorySession.agent_id == agent_id,
                MemorySession.id.in_(session_ids),
            ).all()
        }
    return {
        "data": [
            _entry_response(entry, sessions.get(entry.memory_session_id))
            for entry in entries
        ],
        "total": total,
        "offset": offset,
        "limit": limit,
        "search_type": search_type,
    }


@router.get("/stats")
def memory_stats(
    agent_id: str,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    tenant = get_tenant(db, authorization)
    _tenant_agent(db, tenant.id, agent_id)
    cleanup_expired_memories(db, tenant.id, agent_id)
    counts = dict(
        db.query(MemoryEntry.scope, func.count(MemoryEntry.id)).filter(
            MemoryEntry.tenant_id == tenant.id,
            MemoryEntry.agent_id == agent_id,
        ).group_by(MemoryEntry.scope).all()
    )
    return {
        "agent_id": agent_id,
        "session_entries": counts.get("session", 0),
        "long_term_entries": counts.get("long_term", 0),
        "long_term_memory_hits": db.query(
            func.coalesce(func.sum(MemoryEntry.access_count), 0)
        ).filter(
            MemoryEntry.tenant_id == tenant.id,
            MemoryEntry.agent_id == agent_id,
            MemoryEntry.scope == "long_term",
        ).scalar(),
        "session_count": db.query(MemorySession).filter(
            MemorySession.tenant_id == tenant.id,
            MemorySession.agent_id == agent_id,
        ).count(),
        "long_term_limit": settings.memory_max_long_term_entries,
        "ttl_days": settings.memory_ttl_days,
    }


@router.delete("/sessions/{session_id}")
def delete_session_memory(
    session_id: str,
    agent_id: str,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    tenant = get_tenant(db, authorization)
    _tenant_agent(db, tenant.id, agent_id)
    session = db.query(MemorySession).filter(
        MemorySession.tenant_id == tenant.id,
        MemorySession.agent_id == agent_id,
        MemorySession.external_session_id == session_id,
    ).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Memory session not found")
    deleted = db.query(MemoryEntry).filter(
        MemoryEntry.tenant_id == tenant.id,
        MemoryEntry.agent_id == agent_id,
        MemoryEntry.memory_session_id == session.id,
    ).delete(synchronize_session=False)
    db.delete(session)
    db.commit()
    return {"deleted_entries": deleted, "session_id": session_id}


@router.delete("/clear")
def clear_memory(
    agent_id: str,
    scope: str | None = None,
    session_id: str | None = None,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    tenant = get_tenant(db, authorization)
    _tenant_agent(db, tenant.id, agent_id)
    if scope not in (None, "session", "long_term"):
        raise HTTPException(status_code=400, detail="Invalid memory scope")
    if session_id and scope == "long_term":
        raise HTTPException(status_code=400, detail="session_id cannot be used with long_term scope")
    query = db.query(MemoryEntry).filter(
        MemoryEntry.tenant_id == tenant.id,
        MemoryEntry.agent_id == agent_id,
    )
    sessions = db.query(MemorySession).filter(
        MemorySession.tenant_id == tenant.id,
        MemorySession.agent_id == agent_id,
    )
    if scope:
        query = query.filter(MemoryEntry.scope == scope)
    if session_id:
        session = sessions.filter(MemorySession.external_session_id == session_id).first()
        if session is None:
            raise HTTPException(status_code=404, detail="Memory session not found")
        query = query.filter(MemoryEntry.memory_session_id == session.id)
        sessions = sessions.filter(MemorySession.id == session.id)
    deleted = query.delete(synchronize_session=False)
    if scope in (None, "session") and not session_id:
        sessions.delete(synchronize_session=False)
    elif session_id:
        sessions.delete(synchronize_session=False)
    db.commit()
    return {"deleted_entries": deleted}


@router.patch("/{memory_id}")
def update_memory(
    memory_id: str,
    payload: MemoryUpdate,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    tenant = get_tenant(db, authorization)
    entry = db.query(MemoryEntry).filter(
        MemoryEntry.id == memory_id,
        MemoryEntry.tenant_id == tenant.id,
    ).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    entry.content = payload.content
    if entry.scope == "long_term":
        content_hash = _content_hash(payload.content)
        duplicate = db.query(MemoryEntry.id).filter(
            MemoryEntry.tenant_id == tenant.id,
            MemoryEntry.agent_id == entry.agent_id,
            MemoryEntry.scope == "long_term",
            MemoryEntry.content_hash == content_hash,
            MemoryEntry.id != entry.id,
        ).first()
        if duplicate:
            raise HTTPException(status_code=409, detail="An identical memory already exists")
        entry.content_hash = content_hash
        entry.embedding = _create_embedding(payload.content)
        entry.expires_at = datetime.utcnow() + timedelta(days=settings.memory_ttl_days)
    db.commit()
    db.refresh(entry)
    return _entry_response(entry)


@router.delete("/{memory_id}", status_code=204)
def delete_memory(
    memory_id: str,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    tenant = get_tenant(db, authorization)
    entry = db.query(MemoryEntry).filter(
        MemoryEntry.id == memory_id,
        MemoryEntry.tenant_id == tenant.id,
    ).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    db.delete(entry)
    db.commit()
