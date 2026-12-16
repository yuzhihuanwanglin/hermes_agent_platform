from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models import MemoryEntry, MemorySession


def get_or_create_session(
    db: Session,
    tenant_id: str,
    agent_id: str,
    external_session_id: str,
) -> MemorySession:
    session = db.query(MemorySession).filter(
        MemorySession.tenant_id == tenant_id,
        MemorySession.agent_id == agent_id,
        MemorySession.external_session_id == external_session_id,
    ).first()
    if session is None:
        session = MemorySession(
            tenant_id=tenant_id,
            agent_id=agent_id,
            external_session_id=external_session_id,
        )
        db.add(session)
        db.commit()
        db.refresh(session)
    return session


def build_memory_context(
    db: Session,
    tenant_id: str,
    agent_id: str,
    memory_mode: str,
    session_id: str | None,
    limit: int = 20,
) -> tuple[str | None, list[dict[str, str]]]:
    if memory_mode not in {"none", "session", "long_term"}:
        raise ValueError("Invalid memory mode")
    if limit < 1:
        raise ValueError("Memory limit must be at least 1")
    if memory_mode == "none":
        return None, []

    if not session_id:
        session_id = "default"
    memory_session = get_or_create_session(db, tenant_id, agent_id, session_id)
    entries = db.query(MemoryEntry).filter(
        MemoryEntry.tenant_id == tenant_id,
        MemoryEntry.agent_id == agent_id,
        MemoryEntry.memory_session_id == memory_session.id,
    ).order_by(desc(MemoryEntry.created_at)).limit(limit).all()

    entries.reverse()
    context = [
        {"role": entry.role, "content": entry.content}
        for entry in entries
    ]
    if memory_mode == "long_term":
        long_term = db.query(MemoryEntry).filter(
            MemoryEntry.tenant_id == tenant_id,
            MemoryEntry.agent_id == agent_id,
            MemoryEntry.scope == "long_term",
            MemoryEntry.memory_session_id.is_(None),
        ).order_by(desc(MemoryEntry.created_at)).limit(limit).all()
        context = [
            {"role": entry.role, "content": entry.content}
            for entry in reversed(long_term)
        ] + context
    return memory_session.id, context


def save_conversation(
    db: Session,
    tenant_id: str,
    agent_id: str,
    memory_session_id: str | None,
    prompt: str,
    output: str,
    memory_mode: str,
) -> None:
    if memory_mode not in {"none", "session", "long_term"}:
        raise ValueError("Invalid memory mode")
    if memory_mode == "none":
        return
    entries = [
        MemoryEntry(
            tenant_id=tenant_id,
            agent_id=agent_id,
            memory_session_id=memory_session_id,
            scope="session",
            role="user",
            content=prompt,
        ),
        MemoryEntry(
            tenant_id=tenant_id,
            agent_id=agent_id,
            memory_session_id=memory_session_id,
            scope="session",
            role="assistant",
            content=output,
        ),
    ]
    db.add_all(entries)
    db.commit()
