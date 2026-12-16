from fastapi import APIRouter

router = APIRouter(prefix="/v1/tools", tags=["tools"])


@router.get("")
def list_tools():
    return {
        "data": [
            {"id": "web_search", "status": "available", "type": "network"},
            {"id": "http_request", "status": "available", "type": "network"},
            {"id": "file_read", "status": "available", "type": "file"},
        ]
    }
