from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.domain import User
from app.services.rag_service import ingest_pdf

router = APIRouter(prefix="/documents", tags=["Knowledge Base"])


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed.")

    file_bytes = await file.read()
    chunk_count = await ingest_pdf(file.filename, file_bytes, db)
    return {
        "filename": file.filename,
        "chunk_count": chunk_count,
        "message": "PDF Processed and Indexed Successfully"

    }