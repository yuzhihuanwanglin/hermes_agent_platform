import re
from contextlib import contextmanager

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.credentials import CredentialEncryptionError, active_key_version, encrypt_credential
from app.config import settings
from app.database import get_db
from app.models import Agent, ModelProduct, ModelProvider
from app.observability import audit
from app.providers import (
    DEFAULT_PROTOCOL,
    ModelProviderError,
    PLATFORM_PROVIDER_ID,
    builtin_ids,
    effective_models,
    list_providers,
    resolve_provider,
    resolve_provider_for_write,
    supported_protocols,
    validate_base_url,
    validate_provider_id,
)
from app.routes.admin import require_admin
from app.schemas import ModelProviderCreate, ModelProviderOut, ModelProviderUpdate

router = APIRouter(prefix="/v1/admin/model-providers", tags=["admin"])


@contextmanager
def _as_http_422():
    """Registry validation errors are caller mistakes, not server faults."""
    try:
        yield
    except ModelProviderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _out(row: ModelProvider) -> dict:
    return {
        "id": row.id,
        "name": row.name or row.id,
        "base_url": row.base_url,
        "protocol": row.protocol or DEFAULT_PROTOCOL,
        "api_token_configured": bool(row.api_key_encrypted),
        "models": effective_models(row),
        "capabilities": [str(capability) for capability in (row.capabilities or [])],
        "reasoning_model_pattern": row.reasoning_model_pattern,
        "default_model": row.default_model,
        "fallback_providers": [str(value) for value in (row.fallback_providers or [])],
        "runtime_provider_ref": row.runtime_provider_ref,
        "enabled": bool(row.enabled),
        "builtin": row.id in builtin_ids(),
    }


def _check_reasoning_pattern(value: str | None) -> None:
    pattern = (value or "").strip()
    if not pattern:
        return
    try:
        re.compile(pattern)
    except re.error as exc:
        raise HTTPException(
            status_code=422,
            detail=f"reasoning_model_pattern is not a valid regex: {exc}",
        ) from exc


def _check_fallbacks(db: Session, provider_id: str, fallbacks: list[str]) -> None:
    for target in fallbacks:
        target = validate_provider_id(target)
        if target == provider_id:
            raise HTTPException(status_code=422, detail="fallback_providers must not contain the provider itself")
        try:
            resolve_provider(db, target)
        except ModelProviderError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


def _encrypt_token(token: str) -> str:
    if not settings.model_credential_encryption_key:
        raise HTTPException(status_code=503, detail="MODEL_CREDENTIAL_ENCRYPTION_KEY is not configured")
    try:
        return encrypt_credential(token)
    except CredentialEncryptionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("", response_model=list[ModelProviderOut])
def read_providers(request: Request, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
    return [_out(row) for row in list_providers(db)]


@router.get("/protocols")
def read_protocols(request: Request, authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
    return {"protocols": list(supported_protocols()), "default": DEFAULT_PROTOCOL}


@router.get("/{provider_id}", response_model=ModelProviderOut)
def read_provider(request: Request, provider_id: str, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
    return _out(_resolve_or_404(db, provider_id))


@router.post("", response_model=ModelProviderOut, status_code=201)
def create_provider(
    request: Request,
    payload: ModelProviderCreate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    with _as_http_422():
        provider_id = validate_provider_id(payload.id)
        base_url = validate_base_url(payload.base_url)
    if provider_id in builtin_ids() or db.get(ModelProvider, provider_id) is not None:
        raise HTTPException(status_code=409, detail=f"Provider '{provider_id}' already exists")
    protocol = (payload.protocol or DEFAULT_PROTOCOL).strip()
    if protocol not in supported_protocols():
        raise HTTPException(
            status_code=422,
            detail=f"protocol '{protocol}' has no registered adapter (registered: {', '.join(supported_protocols())})",
        )
    _check_reasoning_pattern(payload.reasoning_model_pattern)
    with _as_http_422():
        _check_fallbacks(db, provider_id, list(payload.fallback_providers))

    row = ModelProvider(
        id=provider_id,
        name=payload.name.strip() or provider_id,
        base_url=base_url,
        protocol=protocol,
        api_key_encrypted=_encrypt_token(payload.api_token) if payload.api_token else None,
        api_key_version=active_key_version() if payload.api_token else None,
        models=[str(model).strip() for model in payload.models if str(model).strip()],
        capabilities=[str(capability).strip() for capability in payload.capabilities if str(capability).strip()],
        reasoning_model_pattern=payload.reasoning_model_pattern,
        default_model=(payload.default_model or "").strip() or None,
        fallback_providers=list(payload.fallback_providers),
        runtime_provider_ref=(payload.runtime_provider_ref or "").strip() or None,
        enabled=payload.enabled,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit("model_provider_created", provider_id=row.id, protocol=row.protocol, base_url=row.base_url)
    return _out(row)


@router.patch("/{provider_id}", response_model=ModelProviderOut)
def update_provider(
    request: Request,
    provider_id: str,
    payload: ModelProviderUpdate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    row = _resolve_or_404(db, provider_id, for_write=True)
    fields = payload.model_dump(exclude_unset=True)

    if "base_url" in fields and fields["base_url"] is not None:
        try:
            row.base_url = validate_base_url(fields["base_url"])
        except ModelProviderError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if "protocol" in fields and fields["protocol"] is not None:
        protocol = fields["protocol"].strip()
        if protocol not in supported_protocols():
            raise HTTPException(
                status_code=422,
                detail=f"protocol '{protocol}' has no registered adapter (registered: {', '.join(supported_protocols())})",
            )
        row.protocol = protocol
    if "reasoning_model_pattern" in fields:
        _check_reasoning_pattern(fields["reasoning_model_pattern"])
        row.reasoning_model_pattern = fields["reasoning_model_pattern"]
    if "fallback_providers" in fields and fields["fallback_providers"] is not None:
        fallbacks = [str(value).strip() for value in fields["fallback_providers"] if str(value).strip()]
        with _as_http_422():
            _check_fallbacks(db, row.id, fallbacks)
        row.fallback_providers = fallbacks
    if "models" in fields and fields["models"] is not None:
        row.models = [str(model).strip() for model in fields["models"] if str(model).strip()]
    if "capabilities" in fields and fields["capabilities"] is not None:
        row.capabilities = [str(capability).strip() for capability in fields["capabilities"] if str(capability).strip()]
    if "default_model" in fields:
        row.default_model = (fields["default_model"] or "").strip() or None
    if "runtime_provider_ref" in fields:
        row.runtime_provider_ref = (fields["runtime_provider_ref"] or "").strip() or None
    if "name" in fields and fields["name"] is not None:
        row.name = fields["name"].strip() or row.id
    if payload.api_token:
        row.api_key_encrypted = _encrypt_token(payload.api_token)
        row.api_key_version = active_key_version()
    if payload.clear_api_token:
        if row.id == PLATFORM_PROVIDER_ID:
            raise HTTPException(
                status_code=422,
                detail="the platform provider takes its token from OPENAI_API_KEY, so there is no stored token to clear",
            )
        row.api_key_encrypted = None
        row.api_key_version = None
    if "enabled" in fields and fields["enabled"] is not None:
        row.enabled = fields["enabled"]

    db.commit()
    db.refresh(row)
    audit("model_provider_updated", provider_id=row.id, changed_fields=sorted(fields))
    return _out(row)


@router.delete("/{provider_id}", status_code=204)
def delete_provider(request: Request, provider_id: str, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
    row = _resolve_or_404(db, provider_id)
    if row.id in builtin_ids():
        raise HTTPException(
            status_code=409,
            detail=f"Provider '{row.id}' is built in; disable it instead of deleting it",
        )
    in_use = db.query(Agent).filter(Agent.model_provider == row.id).count()
    if in_use:
        raise HTTPException(
            status_code=409,
            detail=f"Provider '{row.id}' is still selected by {in_use} Agent(s); reassign them first",
        )
    listed = db.query(ModelProduct).filter(ModelProduct.provider_id == row.id).count()
    if listed:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Provider '{row.id}' backs {listed} marketplace product(s); "
                "delete those products before the provider"
            ),
        )
    fallback_refs = [
        other.id
        for other in db.query(ModelProvider).all()
        if row.id in [str(value) for value in (other.fallback_providers or [])]
    ]
    if fallback_refs:
        raise HTTPException(
            status_code=409,
            detail=f"Provider '{row.id}' is a fallback for {', '.join(sorted(fallback_refs))}; remove those entries first",
        )
    db.delete(row)
    db.commit()
    audit("model_provider_deleted", provider_id=row.id)


def _resolve_or_404(db: Session, provider_id: str, *, for_write: bool = False) -> ModelProvider:
    resolver = resolve_provider_for_write if for_write else resolve_provider
    try:
        return resolver(db, provider_id)
    except ModelProviderError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
