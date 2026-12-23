from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.database import get_db
from app.marketplace import OPEN_CALL_STATUSES
from app.models import Agent, Task, Tenant
from app.credentials import CredentialEncryptionError, active_key_version, encrypt_credential
from app.config import settings
from app.model_ref import ModelRefError, model_segments
from app.providers import (
    PLATFORM_PROVIDER_ID,
    ModelProviderError,
    known_provider_labels,
    model_catalog_refs,
    provider_options,
    resolve_provider,
)
from app.schemas import AgentCreate, AgentModelProviderUpdate, AgentOut, AgentUpdate

router = APIRouter(prefix="/v1/agents", tags=["agents"])


def _resolve_provider_or_422(db: Session, provider_id: str):
    try:
        row = resolve_provider(db, provider_id)
    except ModelProviderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not row.enabled:
        raise HTTPException(status_code=422, detail=f"Model provider '{row.id}' is disabled")
    return row


def _normalize_model_input(
    db: Session, value: str, default_provider: str, *, selected_provider: str | None = None
) -> tuple[str, str]:
    """Accept both unified forms and store the bare model id plus its provider column.

    Keeping the provider in its own column avoids two stored copies of the same fact that
    can drift apart; the unified ``<provider>/<model>`` text is what the API reads back.

    The registry decides which leading segment is a provider, because vendors such as OpenRouter
    name their models ``<namespace>/<id>`` and a positional rule cannot bind those.

    ``selected_provider`` is given only where the caller states the vendor separately from the
    model; there a recognised leading segment may agree with it but never silently replace it.
    """
    try:
        segment, bare = model_segments(value, known_providers=known_provider_labels(db))
    except ModelRefError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if selected_provider and segment and segment != selected_provider:
        raise HTTPException(
            status_code=422,
            detail=f"model segment '{segment}' contradicts the selected provider '{selected_provider}'",
        )
    provider = _resolve_provider_or_422(db, segment or default_provider)
    return provider.id, bare


def _model_catalog_error(db: Session, model: str, provider_id: str) -> HTTPException | None:
    if not settings.enforce_model_catalog:
        return None
    allowed = model_catalog_refs(db)
    if any(ref.provider == provider_id and ref.model == model for ref in allowed):
        return None
    if not allowed:
        return HTTPException(
            status_code=503,
            detail=(
                "ENFORCE_MODEL_CATALOG is true but no enabled row in model_providers declares a "
                "model: declare the models per provider, or set ENFORCE_MODEL_CATALOG to false"
            ),
        )
    return HTTPException(
        status_code=422,
        detail=(
            f"Model '{provider_id}/{model}' is not declared by an enabled row in model_providers "
            f"(current catalog: {', '.join(ref.text for ref in allowed)})"
        ),
    )


@router.get("/model-providers")
def list_model_providers(
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
):
    return {"providers": provider_options(db)}


@router.post("", response_model=AgentOut, status_code=201)
def create_agent(payload: AgentCreate, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    stated_provider = payload.provider
    provider_id, model = _normalize_model_input(
        db, payload.model, stated_provider or PLATFORM_PROVIDER_ID, selected_provider=stated_provider
    )
    catalog_error = _model_catalog_error(db, model, provider_id)
    if catalog_error is not None:
        raise catalog_error
    agent = Agent(
        tenant_id=tenant.id,
        **payload.model_dump(exclude={"model", "provider"}),
        model=model,
        model_provider=provider_id,
    )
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
        "model_ref": agent.model_ref,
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

    provider_row = _resolve_provider_or_422(db, payload.provider)
    _, model = _normalize_model_input(
        db, payload.model, provider_row.id, selected_provider=provider_row.id
    )

    encrypted_key = agent.model_api_key_encrypted
    if provider_row.id == PLATFORM_PROVIDER_ID:
        if payload.api_token:
            raise HTTPException(
                status_code=422,
                detail="api_token must be omitted when using the platform provider",
            )
        encrypted_key = None
    else:
        provider_has_token = bool(provider_row.api_key_encrypted)
        if (
            not payload.api_token
            and not provider_has_token
            and (agent.model_provider != provider_row.id or not encrypted_key)
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    "api_token is required: neither this Agent nor provider "
                    f"'{provider_row.id}' has a stored token"
                ),
            )
        if payload.api_token and not settings.model_credential_encryption_key:
            raise HTTPException(
                status_code=503,
                detail="MODEL_CREDENTIAL_ENCRYPTION_KEY is not configured",
            )
        if payload.api_token:
            try:
                encrypted_key = encrypt_credential(payload.api_token)
            except CredentialEncryptionError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc

    catalog_error = _model_catalog_error(db, model, provider_row.id)
    if catalog_error is not None:
        raise catalog_error

    agent.model_provider = provider_row.id
    agent.model = model
    if payload.model_tier is not None:
        agent.model_tier = payload.model_tier
    agent.model_api_key_encrypted = encrypted_key
    agent.model_api_key_version = active_key_version() if encrypted_key else None
    db.commit()
    db.refresh(agent)
    return {
        "agent_id": agent.id,
        "provider": agent.model_provider,
        "model": agent.model,
        "model_ref": agent.model_ref,
        "model_tier": agent.model_tier,
        "api_token_configured": bool(agent.model_api_key_encrypted),
        "provider_token_configured": bool(provider_row.api_key_encrypted),
    }


@router.patch("/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: str, payload: AgentUpdate, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.tenant_id == tenant.id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    fields = payload.model_dump(exclude_unset=True)
    stated_provider = fields.pop("provider", None)
    if "model" in fields:
        provider_id, model = _normalize_model_input(
            db,
            fields["model"],
            stated_provider or agent.model_provider or PLATFORM_PROVIDER_ID,
            selected_provider=stated_provider,
        )
        catalog_error = _model_catalog_error(db, model, provider_id)
        if catalog_error is not None:
            raise catalog_error
        fields["model"] = model
        fields["model_provider"] = provider_id
    elif stated_provider is not None:
        raise HTTPException(
            status_code=422,
            detail=(
                "provider is applied only together with a model. To move an Agent to another vendor "
                "under the same model id, use PUT /v1/agents/{agent_id}/model-provider: that route "
                "also settles which token the new vendor answers with."
            ),
        )
    for key, value in fields.items():
        setattr(agent, key, value)
    db.commit()
    db.refresh(agent)
    return agent


@router.delete("/{agent_id}", status_code=204)
def delete_agent(agent_id: str, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    agent = db.query(Agent).filter(Agent.id == agent_id, Agent.tenant_id == tenant.id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    open_tasks = db.query(Task).filter(
        Task.agent_id == agent.id,
        Task.status.in_(OPEN_CALL_STATUSES),
    ).count()
    if open_tasks:
        # Task rows cascade on the agent foreign key, so deleting now would erase ledger rows --
        # including calls still in flight -- without the tenant asking for it. The administrator
        # surface guards its deletions the same way.
        raise HTTPException(
            status_code=409,
            detail=(
                f"Agent has {open_tasks} queued or running task(s). Task rows are deleted together "
                "with the Agent, so cancel those tasks first."
            ),
        )
    db.delete(agent)
    db.commit()
