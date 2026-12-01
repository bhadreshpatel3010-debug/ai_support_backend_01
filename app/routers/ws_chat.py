import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.config import settings
from app.core.database import get_db
from app.core.redis_client import check_rate_limit
from app.models.domain import User
from app.services.rag_service import stream_support_reply

router = APIRouter(tags = ["Real-time WebScoket"])

async def authenticate_ws(token: str, db: AsyncSession) -> User | None:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        email: str = payload.get("sub")
        if not email:
            return None
        result = await db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()
    except jwt.PyJWTError:
        return None

@router.websocket("/ws/chat")
async def websocket_chat(
    websocket: WebSocket, 
    token: str, 
    db: AsyncSession = Depends(get_db)
):  
    user = await authenticate_ws(token, db)
    if not user:
        await websocket.close(code=1008)  # Policy Violation
        return

    await websocket.accept()
    try:
        while True:
            question = await websocket.receive_text()
            await check_rate_limit(user.id)

            async for token_chunk in stream_support_reply(user.id, question, db):
                await websocket.send_text(token_chunk)

            await websocket.send_text("[DONE]")  # Indicate end of response

    except WebSocketDisconnect:
        pass

    


