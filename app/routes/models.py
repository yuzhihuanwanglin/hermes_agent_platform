from fastapi import APIRouter

from app.config import settings

router = APIRouter(prefix="/v1/models", tags=["models"])


@router.get("")
def list_models():
    configured = bool(settings.openai_api_key)
    return {
        "data": [
            {
                "id": "gpt-4o-mini",
                "provider": "openai-compatible",
                "status": "available" if configured else "not_configured",
                "capabilities": ["chat"],
            },
        ]
    }
