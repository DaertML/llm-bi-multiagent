"""
bi_platform/agents/clickhouse_agent.py
"""
from __future__ import annotations
 
import asyncio
import json
import logging
import os
from typing import Any, Dict, List
 
import clickhouse_connect
from ollama import AsyncClient as OllamaAsync
 
from agents.models import (
    AgentRole,
    DatabaseEngine,
    QueryResult,
    SQLQuery,
    SubCatalog,
)
 
logger = logging.getLogger(__name__)
 
CH_HOST     = os.getenv("CLICKHOUSE_HOST",     "clickhouse")
CH_PORT     = int(os.getenv("CLICKHOUSE_PORT", "8123"))
CH_USER     = os.getenv("CLICKHOUSE_USER",     "bi_user")
CH_PASS     = os.getenv("CLICKHOUSE_PASSWORD", "bi_pass")
CH_DB       = os.getenv("CLICKHOUSE_DB",       "analytics_db")
OLLAMA_URL  = os.getenv("OLLAMA_URL",          "http://ollama:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL",       "llama3.2")
 
TEXT2SQL_SYSTEM = """You are an expert ClickHouse data analyst.
You will receive:
1. A ClickHouse database schema (tables, columns, types).
2. A business question from the user.
 
Your task is to write a single, correct ClickHouse SELECT query that answers the question.
 
Rules:
- Output ONLY a JSON object with keys:
    "sql"       : the SQL query string
    "reasoning" : a brief explanation of your approach (1-3 sentences)
- Do NOT include markdown fences, preamble, or anything outside the JSON.
- All tables are in the 'analytics_db' database; fully qualify: analytics_db.table_name
- Use ClickHouse-compatible functions: toDate(), formatDateTime(), countIf(), sumIf(), etc.
- For date ranges use: event_at BETWEEN '2024-01-01' AND '2024-12-31'
- Always add ORDER BY and LIMIT 100 unless the question requires otherwise.
- Never use DELETE, INSERT, UPDATE, DROP, or any DDL/DML.
- If the question cannot be answered with the given schema, set sql to "" and explain in reasoning.
"""
 
 
def _schema_prompt(catalog: SubCatalog) -> str:
    lines = [f"Database: {catalog.name} (ClickHouse)\n"]
    for tbl in catalog.tables:
        lines.append(f"\nTable: analytics_db.{tbl.name}")
        if tbl.description:
            lines.append(f"  Description: {tbl.description}")
        for col in tbl.columns:
            pk   = " [ORDER KEY]" if col.is_primary_key else ""
            desc = f"  -- {col.description}" if col.description else ""
            lines.append(f"  {col.name} {col.data_type}{pk}{desc}")
    return "\n".join(lines)
 
 
class ClickHouseAgent:
    role       = AgentRole.CLICKHOUSE_AGENT
    catalog_id = "subcatalog-clickhouse"
 
    def __init__(self) -> None:
        self._client = None
        self._ollama = OllamaAsync(host=OLLAMA_URL)
 
    async def start(self) -> None:
        """Connect to ClickHouse. Raises on failure so the retry loop can catch it."""
        logger.info("ClickHouseAgent: connecting to %s:%s", CH_HOST, CH_PORT)
        # get_client is synchronous – run it in a thread to avoid blocking the event loop
        self._client = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: clickhouse_connect.get_client(
                host=CH_HOST,
                port=CH_PORT,
                username=CH_USER,
                password=CH_PASS,
                database=CH_DB,
                connect_timeout=10,
                send_receive_timeout=30,
            )
        )
        # Verify connectivity
        await asyncio.get_event_loop().run_in_executor(
            None, lambda: self._client.ping()
        )
        logger.info("ClickHouseAgent: client ready")
 
    async def stop(self) -> None:
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
 
    async def answer(
        self,
        question: str,
        catalog: SubCatalog,
        conversation_history: List[Dict[str, str]] | None = None,
    ) -> Dict[str, Any]:
        schema_str = _schema_prompt(catalog)
        messages = [
            {"role": "system", "content": TEXT2SQL_SYSTEM},
            {"role": "user",   "content": f"Schema:\n{schema_str}\n\nQuestion: {question}"},
        ]
 
        raw       = await self._llm_complete(messages)
        sql_query = self._parse_sql_response(raw, catalog)
 
        if not sql_query.sql.strip():
            return {
                "agent": self.role.value, "question": question,
                "error": "Could not generate SQL: " + sql_query.reasoning,
                "data": [], "columns": [],
            }
 
        result    = await self._execute(sql_query.sql)
        narrative = await self._narrate(question, sql_query, result)
 
        return {
            "agent":     self.role.value,
            "catalog":   catalog.name,
            "question":  question,
            "sql":       sql_query.sql,
            "reasoning": sql_query.reasoning,
            "columns":   result.columns,
            "data":      result.rows[:50],
            "row_count": result.row_count,
            "narrative": narrative,
            "error":     result.error,
        }
 
    async def _llm_complete(self, messages: List[Dict]) -> str:
        response = await self._ollama.chat(
            model=OLLAMA_MODEL,
            messages=messages,
            options={"temperature": 0.1, "num_predict": 1024},
        )
        return response["message"]["content"]
 
    @staticmethod
    def _parse_sql_response(raw: str, catalog: SubCatalog) -> SQLQuery:
        cleaned = raw.strip()
        for fence in ("```json", "```"):
            if cleaned.startswith(fence):
                cleaned = cleaned[len(fence):]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
        try:
            data = json.loads(cleaned)
            return SQLQuery(
                sql=data.get("sql", "").strip(),
                database_engine=DatabaseEngine.CLICKHOUSE,
                catalog_id=catalog.catalog_id,
                reasoning=data.get("reasoning", ""),
            )
        except json.JSONDecodeError:
            for line in cleaned.splitlines():
                if line.strip().upper().startswith("SELECT"):
                    return SQLQuery(sql=line.strip(), database_engine=DatabaseEngine.CLICKHOUSE,
                                    catalog_id=catalog.catalog_id, reasoning="Extracted from freeform output.")
            return SQLQuery(sql="", database_engine=DatabaseEngine.CLICKHOUSE,
                            catalog_id=catalog.catalog_id, reasoning=f"Failed to parse: {raw[:200]}")
 
    async def _execute(self, sql: str) -> QueryResult:
        assert self._client is not None
        try:
            result = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self._client.query(sql)
            )
            columns = list(result.column_names)
            rows    = [list(row) for row in result.result_rows]
            return QueryResult(columns=columns, rows=rows, row_count=len(rows), sql_executed=sql)
        except Exception as exc:
            logger.error("CH execute error: %s | SQL: %s", exc, sql)
            return QueryResult(columns=[], rows=[], row_count=0, error=str(exc), sql_executed=sql)
 
    async def _narrate(self, question: str, sql_query: SQLQuery, result: QueryResult) -> str:
        if result.error:
            return f"The query failed with error: {result.error}"
        if result.row_count == 0:
            return "The query returned no results for the given criteria."
        sample     = result.rows[:10]
        sample_str = json.dumps([dict(zip(result.columns, row)) for row in sample], default=str, indent=2)
        prompt = (
            f"Question: {question}\n\nSQL used:\n{sql_query.sql}\n\n"
            f"Result sample ({min(10, result.row_count)} of {result.row_count} rows):\n{sample_str}\n\n"
            "Write a concise, business-friendly answer (2-5 sentences). Do not mention SQL."
        )
        try:
            response = await self._ollama.chat(
                model=OLLAMA_MODEL,
                messages=[{"role": "user", "content": prompt}],
                options={"temperature": 0.3, "num_predict": 512},
            )
            return response["message"]["content"]
        except Exception as exc:
            logger.warning("Narration failed: %s", exc)
            return f"Query returned {result.row_count} rows."
