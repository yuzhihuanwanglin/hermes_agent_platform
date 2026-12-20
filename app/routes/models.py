from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.auth import get_tenant
from app.database import get_db
from app.model_ref import ModelRef
from app.models import Tenant
from app.providers import (
    DEFAULT_PROTOCOL,
    PLATFORM_PROVIDER_ID,
    ModelProviderError,
    model_catalog_refs,
    resolve_provider,
)

router = APIRouter(prefix="/v1/models", tags=["models"])


def _entry(ref: ModelRef, db: Session, *, capability: str) -> dict:
    """One catalog row, attributed to the Hermes Provider that would serve it.

    ``id`` stays the bare vendor model string because that is what the wire accepts; the
    unified ``<provider>/<model>`` form is exposed separately as ``model_ref``.
    """
    provider_id = ref.provider or PLATFORM_PROVIDER_ID
    bare = ModelRef(None, ref.model, ref.variant).text
    text = ref.text if ref.provider else f"{provider_id}/{bare}"
    try:
        row = resolve_provider(db, provider_id)
    except ModelProviderError as exc:
        return {
            "id": bare,
            "provider": provider_id,
            "model_ref": text,
            "status": "unknown_provider",
            "capabilities": [capability],
            "protocol": DEFAULT_PROTOCOL,
            "enabled": False,
            "detail": str(exc),
        }
    configured = bool(row.api_key_encrypted) or (
        row.id == PLATFORM_PROVIDER_ID and bool(settings.openai_api_key)
    )
    return {
        "id": bare,
        "provider": row.id,
        "model_ref": text,
        "status": "available" if configured and row.enabled else "not_configured",
        "capabilities": [capability],
        "protocol": row.protocol or DEFAULT_PROTOCOL,
        "enabled": bool(row.enabled),
        "vendor": row.name or row.id,
    }


@router.get("")
def list_models(db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    """The catalog this deployment will serve, behind the same Bearer key as a task submission.

    Every other route under ``/v1`` refuses an unauthenticated caller, and this one names vendors,
    protocols and whether a token is configured -- the OpenAI convention of an open model list is not
    worth publishing the vendor registry to anyone who can reach the port.
    """
    data = [_entry(ref, db, capability="chat") for ref in model_catalog_refs(db)]
    data.append(_entry(ModelRef(None, settings.embedding_model), db, capability="embedding"))
    return {"data": data, "enforced": settings.enforce_model_catalog}
