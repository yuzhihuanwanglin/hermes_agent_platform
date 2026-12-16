from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.database import get_db
from app.models import Agent
from app.schemas import AgentCreate, AgentOut, AgentUpdate

router = APIRouter(prefix="/v1/agents", tags=["agents"])


@router.post("", response_model=AgentOut, status_code=201)
def create_agent(payload: AgentCreate, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    agent = Agent(tenant_id=tenant.id, **payload.model_dump())
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent


@router.get("", response_model=list[AgentOut])
def list_agents(db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    return db.query(Agent).filter(Agent.tenant_id == tenant.id).all()


@router.get("/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: str, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.tenant_id == tenant.id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


@router.patch("/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: str, payload: AgentUpdate, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.tenant_id == tenant.id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(agent, key, value)
    db.commit()
    db.refresh(agent)
    return agent


@router.delete("/{agent_id}", status_code=204)
def delete_agent(agent_id: str, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.tenant_id == tenant.id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    db.delete(agent)
    db.commit()
