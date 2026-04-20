"""
bi_platform/gateway.py
 
FastAPI application that exposes an OpenAI-compatible /v1/chat/completions
endpoint.  Open WebUI sends requests here; the orchestrator handles them.
"""
from __future__ import annotations
 
import asyncio
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator
 
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
 
from agents.clickhouse_agent import ClickHouseAgent
from agents.models import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionChoice,
    ChatMessage,
)
from agents.orchestrator import OrchestratorAgent
from agents.postgres_agent import PostgresAgent
from catalog.openmetadata_client import OpenMetadataClient
 
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("bi_gateway")
 
_pg_agent: PostgresAgent | None = None
_ch_agent: ClickHouseAgent | None = None
_orchestrator: OrchestratorAgent | None = None
_catalog_client: OpenMetadataClient | None = None
 
 
async def _connect_with_retry(name: str, connect_fn, retries: int = 10, base_wait: float = 3.0):
    """Keep retrying connect_fn until it succeeds or we exhaust retries."""
    for attempt in range(1, retries + 1):
        try:
            await connect_fn()
            logger.info("%s connected on attempt %d", name, attempt)
            return True
        except Exception as exc:
            wait = min(base_wait * attempt, 30)
            logger.warning("%s attempt %d/%d failed: %s – retrying in %.0fs",
                           name, attempt, retries, exc, wait)
            await asyncio.sleep(wait)
    logger.error("%s failed to connect after %d attempts – gateway will start without it", name, retries)
    return False
 
 
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    global _pg_agent, _ch_agent, _orchestrator, _catalog_client
 
    logger.info("=== BI Platform Gateway starting ===")
 
    _catalog_client = OpenMetadataClient()
    _pg_agent = PostgresAgent()
    _ch_agent = ClickHouseAgent()
 
    await _connect_with_retry("PostgreSQL", _pg_agent.start)
    await _connect_with_retry("ClickHouse", _ch_agent.start)
 
    _orchestrator = OrchestratorAgent(
        catalog_client=_catalog_client,
        postgres_agent=_pg_agent,
        clickhouse_agent=_ch_agent,
    )
 
    logger.info("=== Gateway ready ===")
    yield
 
    if _pg_agent:
        await _pg_agent.stop()
    if _ch_agent:
        await _ch_agent.stop()
    if _catalog_client:
        await _catalog_client.aclose()
    logger.info("=== Gateway stopped ===")
 
 
app = FastAPI(
    title="BI Platform Agent Gateway",
    description="Multi-agent Text2SQL BI platform – OpenAI-compatible API",
    version="1.0.0",
    lifespan=lifespan,
)
 
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
 
 
@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "model": "bi-assistant"}
 
 
@app.get("/v1/models")
async def list_models() -> dict:
    return {
        "object": "list",
        "data": [
            {
                "id": "bi-assistant",
                "object": "model",
                "created": 1700000000,
                "owned_by": "bi-platform",
            }
        ],
    }
 
 
@app.post("/v1/chat/completions")
async def chat_completions(request: ChatCompletionRequest):
    if _orchestrator is None:
        raise HTTPException(status_code=503, detail="Orchestrator not initialised")
 
    history = [{"role": m.role, "content": m.content} for m in request.messages[:-1]]
    user_message = request.messages[-1].content if request.messages else ""
 
    if not user_message.strip():
        raise HTTPException(status_code=400, detail="Empty user message")
 
    if request.stream:
        return StreamingResponse(
            _stream_response(user_message, history),
            media_type="text/event-stream",
        )
 
    try:
        answer = await _orchestrator.process(
            user_message=user_message,
            conversation_history=history,
        )
    except Exception as exc:
        logger.exception("Orchestrator error: %s", exc)
        answer = f"Sorry, I encountered an error processing your request: {exc}"
 
    return ChatCompletionResponse(
        id=f"chatcmpl-{uuid.uuid4().hex[:12]}",
        created=int(time.time()),
        model=request.model,
        choices=[
            ChatCompletionChoice(
                message=ChatMessage(role="assistant", content=answer)
            )
        ],
    )
 
 
async def _stream_response(user_message: str, history: list) -> AsyncGenerator[str, None]:
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())
 
    try:
        answer = await _orchestrator.process(
            user_message=user_message,
            conversation_history=history,
        )
    except Exception as exc:
        logger.exception("Stream orchestrator error: %s", exc)
        answer = f"Error: {exc}"
 
    words = answer.split(" ")
    for i, word in enumerate(words):
        chunk_content = word + (" " if i < len(words) - 1 else "")
        chunk = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": "bi-assistant",
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "content": chunk_content},
                    "finish_reason": None,
                }
            ],
        }
        yield f"data: {json.dumps(chunk)}\n\n"
        await asyncio.sleep(0.01)
 
    final = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": "bi-assistant",
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    }
    yield f"data: {json.dumps(final)}\n\n"
    yield "data: [DONE]\n\n"
 
 
@app.post("/debug/postgres")
async def debug_postgres(payload: dict) -> dict:
    if _pg_agent is None or _catalog_client is None:
        raise HTTPException(503, "Agent not ready")
    cat = await _catalog_client.get_subcatalog("subcatalog-postgres")
    return await _pg_agent.answer(payload.get("question", ""), cat)
 
 
@app.post("/debug/clickhouse")
async def debug_clickhouse(payload: dict) -> dict:
    if _ch_agent is None or _catalog_client is None:
        raise HTTPException(503, "Agent not ready")
    cat = await _catalog_client.get_subcatalog("subcatalog-clickhouse")
    return await _ch_agent.answer(payload.get("question", ""), cat)
 
 
@app.get("/debug/catalog")
async def debug_catalog() -> dict:
    if _catalog_client is None:
        raise HTTPException(503, "Catalog not ready")
    main = await _catalog_client.get_main_catalog()
    return main.model_dump()
 
 
if __name__ == "__main__":
    uvicorn.run(
        "gateway:app",
        host="0.0.0.0",
        port=8000,
        log_level=LOG_LEVEL.lower(),
        reload=False,
    )
