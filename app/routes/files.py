from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile, File
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.config import settings
from app.database import get_db
from app.models import FileAsset

router = APIRouter(prefix="/v1/files", tags=["files"])


@router.post("")
async def upload_file(
    upload: UploadFile = File(...),
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    tenant = get_tenant(db, authorization)
    content = await upload.read(settings.file_max_size_bytes + 1)
    if len(content) > settings.file_max_size_bytes:
        raise HTTPException(status_code=413, detail="File exceeds maximum size")

    file_id = str(uuid4())
    root = Path(settings.file_storage_root) / tenant.id
    root.mkdir(parents=True, exist_ok=True)
    storage_path = root / file_id
    storage_path.write_bytes(content)

    asset = FileAsset(
        id=file_id,
        tenant_id=tenant.id,
        filename=Path(upload.filename or "unnamed").name,
        content_type=upload.content_type or "application/octet-stream",
        size_bytes=len(content),
        sha256=sha256(content).hexdigest(),
        storage_path=str(storage_path),
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return {
        "id": asset.id,
        "filename": asset.filename,
        "content_type": asset.content_type,
        "size_bytes": asset.size_bytes,
        "sha256": asset.sha256,
    }


@router.get("")
def list_files(db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    return {
        "data": [
            {
                "id": asset.id,
                "filename": asset.filename,
                "content_type": asset.content_type,
                "size_bytes": asset.size_bytes,
                "sha256": asset.sha256,
            }
            for asset in db.query(FileAsset).filter(FileAsset.tenant_id == tenant.id).all()
        ]
    }


@router.get("/{file_id}")
def get_file(file_id: str, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    asset = db.query(FileAsset).filter(
        FileAsset.id == file_id,
        FileAsset.tenant_id == tenant.id,
    ).first()
    if asset is None:
        raise HTTPException(status_code=404, detail="File not found")
    path = Path(asset.storage_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File data not found")
    return FileResponse(path, filename=asset.filename, media_type=asset.content_type)


@router.delete("/{file_id}", status_code=204)
def delete_file(file_id: str, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    asset = db.query(FileAsset).filter(
        FileAsset.id == file_id,
        FileAsset.tenant_id == tenant.id,
    ).first()
    if asset is None:
        raise HTTPException(status_code=404, detail="File not found")
    Path(asset.storage_path).unlink(missing_ok=True)
    db.delete(asset)
    db.commit()
