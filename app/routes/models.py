from fastapi import APIRouter

from app.config import settings

router = APIRouter(prefix="/v1/models", tags=["models"])


@router.get("")
def list_models():
    configured = bool(settings.openai_api_key)
    data = [
        {
            "id": model,
            "provider": "openai-compatible",
            "status": "available" if configured else "not_configured",
            "capabilities": ["chat"],
        }
        for model in settings.model_catalog
    ]
    data.append(
        {
            "id": settings.embedding_model,
            "provider": "openai-compatible",
            "status": "available" if configured else "not_configured",
            "capabilities": ["embedding"],
        }
    )
    return {"data": data, "enforced": settings.enforce_model_catalog}
