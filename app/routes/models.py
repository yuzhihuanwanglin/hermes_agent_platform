from fastapi import APIRouter

router = APIRouter(prefix="/v1/models", tags=["models"])


@router.get("")
def list_models():
    return {
        "data": [
            {"id": "gpt-4o-mini", "provider": "openai-compatible", "status": "available", "capabilities": ["chat"]},
            {"id": "claude-3-5-sonnet", "provider": "anthropic-compatible", "status": "available", "capabilities": ["chat"]},
        ]
    }
