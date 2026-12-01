from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.domain import User
from app.schemas.api_schemas import ChatRequest, ChatResponse
from app.services.rag_service import generate_support_reply


router = APIRouter(prefix="/chat", tags=["Customer Support"])


@router.post("/support", response_model=ChatResponse)
async def ask_support(
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)

):
    reply = await generate_support_reply(current_user.id, request.question, db)
    return ChatResponse(reply=reply)

    

