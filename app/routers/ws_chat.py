import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.config import settings
from app.core.database import get_db
from app.core.redis_client import check_rate_limit
from app.models.domain import User
from app.services.rag_service import stream_support_reply


