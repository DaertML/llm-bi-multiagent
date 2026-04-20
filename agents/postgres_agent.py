"""
bi_platform/agents/postgres_agent.py

Agent that converts natural-language questions into PostgreSQL queries,
executes them, and returns structured results.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, List

import asyncpg
from ollama import AsyncClient as OllamaAsync

from agents.models import (
    AgentRole,
    DatabaseEngine,
    QueryResult,
    SQLQuery,
    SubCatalog,
)

logger = logging.getLogger(__name__)

POSTGRES_DSN = os.getenv(
    "POSTGRES_DSN", "postgresql://bi_user:bi_pass@postgres:5432/sales_db"
)
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")

# ── Prompt templates ─────────────────────────────────────────────────────

TEXT2SQL_SYSTEM = """You are an expert PostgreSQL data analyst.
You will receive:
1. A database schema (tables, columns, types, relationships).
2. A business question from the user.

Your task is to write a single, correct PostgreSQL SELECT query that answers the question.

Rules:
- Output ONLY a JSON object with keys:
    "sql"       : the SQL query string
    "reasoning" : a brief explanation of your approach (1-3 sentences)
- Do NOT include markdown fences, preamble, or anything outside the JSON.
- Use table aliases for readability.
- Prefer views (v_order_summary, v_product_sales) when they simplify the query.
- Always add ORDER BY and LIMIT 100 unless the question requires otherwise.
- Never use DELETE, INSERT, UPDATE, DROP, or any DDL/DML.
- If the question cannot be answered with the given schema, set sql to "" and explain in reasoning.
"""


def _schema_prompt(catalog: SubCatalog) -> str:
    lines = [f"Database: {catalog.name} (PostgreSQL)\n"]
    for tbl in catalog.tables:
        lines.append(f"\nTable/View: {tbl.name}")
        if tbl.description:
            lines.append(f"  Description: {tbl.description}")
        for col in tbl.columns:
            pk = " [PK]" if col.is_primary_key else ""
            fk = f" [FK → {col.references}]" if col.is_foreign_key else ""
            desc = f"  -- {col.description}" if col.description else ""
            lines.append(f"  {col.name} {col.data_type}{pk}{fk}{desc}")
    return "\n".join(lines)


# ── Agent class ───────────────────────────────────────────────────────────

class PostgresAgent:
    role = AgentRole.POSTGRES_AGENT
    catalog_id = "subcatalog-postgres"

    def __init__(self) -> None:
        self._pool: asyncpg.Pool | None = None
        self._ollama = OllamaAsync(host=OLLAMA_URL)

    async def start(self) -> None:
        logger.info("PostgresAgent: connecting to %s", POSTGRES_DSN)
        self._pool = await asyncpg.create_pool(
            dsn=POSTGRES_DSN, min_size=1, max_size=5, command_timeout=30
        )
        logger.info("PostgresAgent: pool ready")

    async def stop(self) -> None:
        if self._pool:
            await self._pool.close()

    # ── Core method ───────────────────────────────────────────────────

    async def answer(
        self,
        question: str,
        catalog: SubCatalog,
        conversation_history: List[Dict[str, str]] | None = None,
    ) -> Dict[str, Any]:
        """
        Given a natural-language question and the sub-catalog schema,
        generate SQL, execute it, and return a dict with results + explanation.
        """
        schema_str = _schema_prompt(catalog)

        messages = [
            {"role": "system", "content": TEXT2SQL_SYSTEM},
            {
                "role": "user",
                "content": (
                    f"Schema:\n{schema_str}\n\n"
                    f"Question: {question}"
                ),
            },
        ]

        # ── LLM: generate SQL ─────────────────────────────────────────
        raw = await self._llm_complete(messages)
        sql_query = self._parse_sql_response(raw, catalog)

        if not sql_query.sql.strip():
            return {
                "agent": self.role.value,
                "question": question,
                "error": "Could not generate SQL: " + sql_query.reasoning,
                "data": [],
                "columns": [],
            }

        # ── Execute ───────────────────────────────────────────────────
        result = await self._execute(sql_query.sql)

        # ── LLM: narrate results ──────────────────────────────────────
        narrative = await self._narrate(question, sql_query, result)

        return {
            "agent": self.role.value,
            "catalog": catalog.name,
            "question": question,
            "sql": sql_query.sql,
            "reasoning": sql_query.reasoning,
            "columns": result.columns,
            "data": result.rows[:50],   # cap for response size
            "row_count": result.row_count,
            "narrative": narrative,
            "error": result.error,
        }

    # ── Private helpers ───────────────────────────────────────────────

    async def _llm_complete(self, messages: List[Dict]) -> str:
        response = await self._ollama.chat(
            model=OLLAMA_MODEL,
            messages=messages,
            options={"temperature": 0.1, "num_predict": 1024},
        )
        return response["message"]["content"]

    @staticmethod
    def _parse_sql_response(raw: str, catalog: SubCatalog) -> SQLQuery:
        """Extract JSON from LLM output."""
        # Strip potential markdown fences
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
                database_engine=DatabaseEngine.POSTGRESQL,
                catalog_id=catalog.catalog_id,
                reasoning=data.get("reasoning", ""),
            )
        except json.JSONDecodeError:
            # Attempt to extract SQL from freeform text
            for line in cleaned.splitlines():
                if line.strip().upper().startswith("SELECT"):
                    return SQLQuery(
                        sql=line.strip(),
                        database_engine=DatabaseEngine.POSTGRESQL,
                        catalog_id=catalog.catalog_id,
                        reasoning="Extracted from freeform LLM output.",
                    )
            return SQLQuery(
                sql="",
                database_engine=DatabaseEngine.POSTGRESQL,
                catalog_id=catalog.catalog_id,
                reasoning=f"Failed to parse LLM response: {raw[:200]}",
            )

    async def _execute(self, sql: str) -> QueryResult:
        assert self._pool is not None, "Pool not initialised – call start() first"
        try:
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(sql)
                if not rows:
                    return QueryResult(columns=[], rows=[], row_count=0, sql_executed=sql)
                columns = list(rows[0].keys())
                data = [list(row.values()) for row in rows]
                return QueryResult(
                    columns=columns,
                    rows=data,
                    row_count=len(data),
                    sql_executed=sql,
                )
        except Exception as exc:
            logger.error("PG execute error: %s | SQL: %s", exc, sql)
            return QueryResult(
                columns=[], rows=[], row_count=0,
                error=str(exc), sql_executed=sql
            )

    async def _narrate(
        self,
        question: str,
        sql_query: SQLQuery,
        result: QueryResult,
    ) -> str:
        if result.error:
            return f"The query failed with error: {result.error}"
        if result.row_count == 0:
            return "The query returned no results for the given criteria."

        sample = result.rows[:10]
        sample_str = json.dumps(
            [dict(zip(result.columns, row)) for row in sample],
            default=str,
            indent=2,
        )

        prompt = (
            f"Question: {question}\n\n"
            f"SQL used:\n{sql_query.sql}\n\n"
            f"Result sample ({min(10, result.row_count)} of {result.row_count} rows):\n"
            f"{sample_str}\n\n"
            "Write a concise, business-friendly answer (2–5 sentences) that directly "
            "addresses the question based on the data. Do not mention SQL."
        )
        try:
            response = await self._ollama.chat(
                model=OLLAMA_MODEL,
                messages=[{"role": "user", "content": prompt}],
                options={"temperature": 0.3, "num_predict": 512},
            )
            return response["message"]["content"]
        except Exception as exc:
            logger.warning("Narration LLM call failed: %s", exc)
            return f"Query returned {result.row_count} rows."
