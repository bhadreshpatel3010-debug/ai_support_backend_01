import io
from collections.abc import AsyncGenerator
from pypdf import PdfReader
from google import genai
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.config import settings
from app.core.redis_client import get_cached_history, append_cached_history
from app.models.domain import DocumentChunk, ChatHistory

client = genai.Client(api_key=settings.GEMINI_API_KEY)


def extract_text_from_pdf(file_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(file_bytes))
    pages_text = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages_text)


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 150) -> list[str]:
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start += chunk_size - overlap
    return chunks


async def get_embedding(text: str) -> list[float]:
    response = await client.aio.models.embed_content(
        model="text-embedding-004",
        contents=text,
    )
    return response.embeddings[0].values


async def ingest_pdf(filename: str, file_bytes: bytes, db: AsyncSession) -> int:
    raw_text = extract_text_from_pdf(file_bytes)
    chunks = chunk_text(raw_text)

    for chunk in chunks:
        vector = await get_embedding(chunk)
        db.add(DocumentChunk(filename=filename, content=chunk, embedding=vector))

    await db.commit()
    return len(chunks)


async def _build_rag_prompt(user_id: int, question: str, db: AsyncSession) -> str:
    """Shared helper: searches pgvector + Redis history and builds the LLM prompt."""
    # 1. Vector similarity search in PostgreSQL (pgvector)
    query_vector = await get_embedding(question)
    stmt = (
        select(DocumentChunk)
        .order_by(DocumentChunk.embedding.cosine_distance(query_vector))
        .limit(4)
    )
    result = await db.execute(stmt)
    top_chunks = result.scalars().all()
    context_text = "\n---\n".join([f"[{c.filename}]: {c.content}" for c in top_chunks])

    # 2. Fetch recent chat history from Redis (fast in-memory cache)
    past_messages = await get_cached_history(user_id)
    history_text = "\n".join(
        [f"{m['role'].capitalize()}: {m['message']}" for m in past_messages]
    )

    return f"""You are a helpful customer support assistant.
Answer the customer's question using ONLY the Company Knowledge Base below.
If the answer is not in the knowledge base, politely say you don't have that information and offer to connect them with a human agent.

Company Knowledge Base:
{context_text if context_text else "No documents uploaded yet."}

Recent Conversation:
{history_text}

Customer Question: {question}
"""


async def _save_conversation(user_id: int, question: str, reply: str, db: AsyncSession):
    """Shared helper: saves conversation turn to both Redis and PostgreSQL."""
    await append_cached_history(user_id, "user", question)
    await append_cached_history(user_id, "assistant", reply)

    db.add(ChatHistory(user_id=user_id, role="user", message=question))
    db.add(ChatHistory(user_id=user_id, role="assistant", message=reply))
    await db.commit()


# Used by HTTP POST /chat (returns full reply at once)
async def generate_support_reply(user_id: int, question: str, db: AsyncSession) -> str:
    prompt = await _build_rag_prompt(user_id, question, db)

    response = await client.aio.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    reply = response.text

    await _save_conversation(user_id, question, reply, db)
    return reply


# Used by WebSocket /ws/chat (streams reply word-by-word)
async def stream_support_reply(
    user_id: int, question: str, db: AsyncSession
) -> AsyncGenerator[str, None]:
    prompt = await _build_rag_prompt(user_id, question, db)

    full_reply = []
    response_stream = await client.aio.models.generate_content_stream(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    async for chunk in response_stream:
        if chunk.text:
            full_reply.append(chunk.text)
            yield chunk.text

    complete_text = "".join(full_reply)
    await _save_conversation(user_id, question, complete_text, db)
