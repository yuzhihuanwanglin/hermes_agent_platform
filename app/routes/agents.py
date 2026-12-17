from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.database import get_db
from app.models import Agent, Tenant
from app.credentials import CredentialEncryptionError, encrypt_credential
from app.config import settings
from app.providers import MODEL_PROVIDER_OPTIONS
from app.schemas import AgentCreate, AgentModelProviderUpdate, AgentOut, AgentUpdate

router = APIRouter(prefix="/v1/agents", tags=["agents"])


@router.get("/model-providers")
def list_model_providers():
    return {"providers": MODEL_PROVIDER_OPTIONS}


@router.post("", response_model=AgentOut, status_code=201)
def create_agent(payload: AgentCreate, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    if settings.enforce_model_catalog and payload.model not in settings.model_catalog:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Model '{payload.model}' is not listed in AVAILABLE_MODELS "
                f"(current catalog: {', '.join(settings.model_catalog) or 'empty'})"
            ),
        )
    agent = Agent(tenant_id=tenant.id, **payload.model_dump())
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent


@router.get("", response_model=list[AgentOut])
def list_agents(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    return db.query(Agent).filter(Agent.tenant_id == tenant.id).all()


@router.get("/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: str, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.tenant_id == tenant.id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


@router.get("/{agent_id}/model-provider")
def get_agent_model_provider(
    agent_id: str,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
):
    agent = db.query(Agent).filter(
        Agent.id == agent_id,
        Agent.tenant_id == tenant.id,
    ).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {
        "agent_id": agent.id,
        "provider": agent.model_provider,
        "model": agent.model,
        "model_tier": agent.model_tier,
        "api_token_configured": bool(agent.model_api_key_encrypted),
    }


@router.put("/{agent_id}/model-provider")
def update_agent_model_provider(
    agent_id: str,
    payload: AgentModelProviderUpdate,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
):
    agent = db.query(Agent).filter(
        Agent.id == agent_id,
        Agent.tenant_id == tenant.id,
    ).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    encrypted_key = agent.model_api_key_encrypted
    if payload.provider == "platform":
        if payload.api_token:
            raise HTTPException(
                status_code=422,
                detail="api_token must be omitted when using the platform provider",
            )
        encrypted_key = None
    else:
        if (
            not payload.api_token
            and (agent.model_provider != payload.provider or not encrypted_key)
        ):
            raise HTTPException(
                status_code=422,
                detail="api_token is required when configuring a provider",
            )
        if not settings.model_credential_encryption_key:
            raise HTTPException(
                status_code=503,
                detail="MODEL_CREDENTIAL_ENCRYPTION_KEY is not configured",
            )
        if payload.api_token:
            try:
                encrypted_key = encrypt_credential(payload.api_token)
            except CredentialEncryptionError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc

    agent.model_provider = payload.provider
    agent.model = payload.model
    agent.model_tier = payload.model_tier
    agent.model_api_key_encrypted = encrypted_key
    db.commit()
    db.refresh(agent)
    return {
        "agent_id": agent.id,
        "provider": agent.model_provider,
        "model": agent.model,
        "model_tier": agent.model_tier,
        "api_token_configured": bool(agent.model_api_key_encrypted),
    }


@router.patch("/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: str, payload: AgentUpdate, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.tenant_id == tenant.id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(agent, key, value)
    db.commit()
    db.refresh(agent)
    return agent


@router.delete("/{agent_id}", status_code=204)
def delete_agent(agent_id: str, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.tenant_id == tenant.id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    db.delete(agent)
    db.commit()
