"""
bi_platform/agents/models.py
Pydantic data models shared across the platform.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ── Catalog / Schema models ────────────────────────────────────────────────

class ColumnSchema(BaseModel):
    name: str
    data_type: str
    nullable: bool = True
    description: Optional[str] = None
    is_primary_key: bool = False
    is_foreign_key: bool = False
    references: Optional[str] = None  # "table.column"


class TableSchema(BaseModel):
    name: str
    description: Optional[str] = None
    columns: List[ColumnSchema] = Field(default_factory=list)
    row_count_approx: Optional[int] = None
    tags: List[str] = Field(default_factory=list)


class SubCatalog(BaseModel):
    """Metadata entry for one agent's database sub-catalog."""
    catalog_id: str
    name: str
    description: str
    database_type: str          # "postgresql" | "clickhouse"
    agent_id: str
    tables: List[TableSchema] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)


class MainCatalog(BaseModel):
    """Top-level catalog listing all sub-catalogs (without full table details)."""
    subcatalogs: List[SubCatalogSummary] = Field(default_factory=list)


class SubCatalogSummary(BaseModel):
    catalog_id: str
    name: str
    description: str
    database_type: str
    agent_id: str
    table_names: List[str]
    tags: List[str] = Field(default_factory=list)


# ── Query models ──────────────────────────────────────────────────────────

class DatabaseEngine(str, Enum):
    POSTGRESQL = "postgresql"
    CLICKHOUSE = "clickhouse"


class SQLQuery(BaseModel):
    sql: str
    database_engine: DatabaseEngine
    catalog_id: str
    reasoning: str  # LLM chain-of-thought


class QueryResult(BaseModel):
    columns: List[str]
    rows: List[List[Any]]
    row_count: int
    error: Optional[str] = None
    sql_executed: Optional[str] = None


# ── Agent / Message models ────────────────────────────────────────────────

class AgentRole(str, Enum):
    ORCHESTRATOR = "orchestrator"
    POSTGRES_AGENT = "postgres_agent"
    CLICKHOUSE_AGENT = "clickhouse_agent"


class AgentMessage(BaseModel):
    role: AgentRole
    content: str
    metadata: Dict[str, Any] = Field(default_factory=dict)


class PlanStep(BaseModel):
    """One step in the orchestrator's execution plan."""
    agent_id: str
    catalog_id: str
    sub_question: str  # What this agent should answer
    depends_on: List[int] = Field(default_factory=list)  # indices of prior steps


class ExecutionPlan(BaseModel):
    steps: List[PlanStep]
    reasoning: str


# ── OpenAI-compatible API models ──────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str  # "user" | "assistant" | "system"
    content: str


class ChatCompletionRequest(BaseModel):
    model: str = "bi-assistant"
    messages: List[ChatMessage]
    stream: bool = False
    temperature: float = 0.1
    max_tokens: int = 4096


class ChatCompletionChoice(BaseModel):
    index: int = 0
    message: ChatMessage
    finish_reason: str = "stop"


class ChatCompletionResponse(BaseModel):
    id: str
    object: str = "chat.completion"
    created: int
    model: str
    choices: List[ChatCompletionChoice]
    usage: Dict[str, int] = Field(default_factory=lambda: {
        "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0
    })
