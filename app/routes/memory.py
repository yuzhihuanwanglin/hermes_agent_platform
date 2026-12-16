from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.database import get_db
from app.models import Agent, MemoryEntry, MemorySession

router = APIRouter(prefix="/v1/memory", tags=["memory"])


class MemoryCreate(BaseModel):
    agent_id: str
    content: str = Field(min_length=1, max_length=10000)
    scope: str = Field(default="long_term", pattern="^(session|long_term)$")
    session_id: str | None = Field(default=None, max_length=128)


class MemoryUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)


@router.post("")
def create_memory(payload: MemoryCreate, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    agent = db.query(Agent).filter(Agent.id == payload.agent_id, Agent.tenant_id == tenant.id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    session_id = None
    if payload.scope == "session":
        if not payload.session_id:
            raise HTTPException(status_code=400, detail="session_id is required for session memory")
        memory_session = db.query(MemorySession).filter(
            MemorySession.tenant_id == tenant.id,
            MemorySession.agent_id == agent.id,
            MemorySession.external_session_id == payload.session_id,
        ).first()
        if memory_session is None:
            memory_session = MemorySession(
                tenant_id=tenant.id,
                agent_id=agent.id,
                external_session_id=payload.session_id,
            )
            db.add(memory_session)
            db.commit()
            db.refresh(memory_session)
        session_id = memory_session.id

    entry = MemoryEntry(
        tenant_id=tenant.id,
        agent_id=agent.id,
        memory_session_id=session_id,
        scope=payload.scope,
        role="user",
        content=payload.content,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return {
        "id": entry.id,
        "tenant_id": entry.tenant_id,
        "agent_id": entry.agent_id,
        "scope": entry.scope,
        "content": entry.content,
        "session_id": payload.session_id,
    }


@router.get("")
def list_memory(agent_id: str, scope: str | None = None, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    if scope not in (None, "session", "long_term"):
        raise HTTPException(status_code=400, detail="Invalid memory scope")
    query = db.query(MemoryEntry).filter(
        MemoryEntry.tenant_id == tenant.id,
        MemoryEntry.agent_id == agent_id,
    )
    if scope:
        query = query.filter(MemoryEntry.scope == scope)
    entries = query.order_by(MemoryEntry.created_at.desc()).all()
    result = []
    for entry in entries:
        session_id = None
        if entry.memory_session_id:
            memory_session = db.query(MemorySession).filter(MemorySession.id == entry.memory_session_id).first()
            if memory_session:
                session_id = memory_session.external_session_id
        result.append({
            "id": entry.id,
            "agent_id": entry.agent_id,
            "scope": entry.scope,
            "role": entry.role,
            "content": entry.content,
            "session_id": session_id,
        })
    return {"data": result}


@router.patch("/{memory_id}")
def update_memory(memory_id: str, payload: MemoryUpdate, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    entry = db.query(MemoryEntry).filter(MemoryEntry.id == memory_id, MemoryEntry.tenant_id == tenant.id).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    entry.content = payload.content
    db.commit()
    db.refresh(entry)
    return {"id": entry.id, "agent_id": entry.agent_id, "scope": entry.scope, "content": entry.content}


@router.delete("/{memory_id}", status_code=204)
def delete_memory(memory_id: str, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    entry = db.query(MemoryEntry).filter(MemoryEntry.id == memory_id, MemoryEntry.tenant_id == tenant.id).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    db.delete(entry)
    db.commit()
