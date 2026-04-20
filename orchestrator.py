"""
bi_platform/agents/orchestrator.py
 
Central orchestrator agent.
 
Flow:
1. Fetch the Main Catalog from OpenMetadata (summary of all sub-catalogs).
2. Ask the LLM which sub-catalog(s) are needed to answer the question.
3. Fetch the full schema for each selected sub-catalog.
4. Dispatch questions to the appropriate specialist agents (Postgres / ClickHouse).
5. Merge results and produce a unified assistant response.
"""
from __future__ import annotations
 
import json
import logging
import os
from typing import Any, Dict, List
 
from ollama import AsyncClient as OllamaAsync
 
from agents.models import AgentRole, ExecutionPlan, MainCatalog, PlanStep
from catalog.openmetadata_client import OpenMetadataClient
 
logger = logging.getLogger(__name__)
 
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
 
# ── Prompt: catalog routing ───────────────────────────────────────────────
 
ROUTING_SYSTEM = """You are a data routing expert for a multi-database BI platform.
You will receive:
1. A main catalog listing available data sources (name, description, tables).
2. A user question.
 
Your task is to decide which data source(s) should be queried to answer the question.
 
Output ONLY a JSON object:
{
  "steps": [
    {
      "agent_id": "<agent_id from catalog>",
      "catalog_id": "<catalog_id from catalog>",
      "sub_question": "<exactly what this agent should answer>",
      "depends_on": []
    }
  ],
  "reasoning": "<why you chose these sources>"
}
 
Rules:
- Include only the data sources necessary.
- If the question spans multiple sources, include multiple steps.
- sub_question must be self-contained (the agent won't see other steps).
- If uncertain, prefer both sources.
- Never output anything outside the JSON.
"""
 
MERGE_SYSTEM = """You are a senior business intelligence analyst.
You receive results from one or more specialist data agents and must synthesize
a clear, professional, business-friendly response.
 
Guidelines:
- Answer the user's question directly and concisely.
- Highlight key numbers, trends, or insights.
- If results come from multiple sources, integrate them coherently.
- Format numbers nicely (e.g., "$12,345.67", "1,200 sessions").
- Use markdown tables where helpful.
- Do NOT mention SQL, databases, or internal system names.
- Keep the answer under 500 words unless detail is explicitly requested.
"""
 
 
class OrchestratorAgent:
    role = AgentRole.ORCHESTRATOR
 
    def __init__(
        self,
        catalog_client: OpenMetadataClient,
        postgres_agent: Any,
        clickhouse_agent: Any,
    ) -> None:
        self._catalog = catalog_client
        self._agents: Dict[str, Any] = {
            "postgres_agent": postgres_agent,
            "clickhouse_agent": clickhouse_agent,
        }
        self._ollama = OllamaAsync(host=OLLAMA_URL)
 
    # ── Main entry point ──────────────────────────────────────────────
 
    async def process(
        self,
        user_message: str,
        conversation_history: List[Dict[str, str]] | None = None,
    ) -> str:
        """
        Full pipeline: catalog lookup → routing → execution → merge.
        Returns a markdown-formatted assistant response.
        """
        history = conversation_history or []
 
        # 1. Fetch the main catalog (lightweight)
        main_catalog: MainCatalog = await self._catalog.get_main_catalog()
        catalog_summary = self._format_catalog_summary(main_catalog)
 
        # 2. Route: decide which sub-catalog(s) to query
        plan = await self._route(user_message, catalog_summary)
        logger.info("Execution plan: %s", plan.model_dump_json(indent=2))
 
        if not plan.steps:
            return (
                "I couldn't find a relevant data source for your question. "
                "Currently available topics: sales transactions (customers, orders, products) "
                "and web/marketing analytics (sessions, campaigns, KPIs)."
            )
 
        # 3. Execute each step
        agent_results: List[Dict[str, Any]] = []
        for step in plan.steps:
            agent = self._agents.get(step.agent_id)
            if agent is None:
                logger.warning("Unknown agent_id: %s", step.agent_id)
                continue
 
            # Fetch full sub-catalog schema
            subcatalog = await self._catalog.get_subcatalog(step.catalog_id)
            if subcatalog is None:
                logger.error("Sub-catalog not found: %s", step.catalog_id)
                agent_results.append({
                    "agent": step.agent_id,
                    "error": f"Sub-catalog '{step.catalog_id}' not found.",
                })
                continue
 
            result = await agent.answer(
                question=step.sub_question,
                catalog=subcatalog,
                conversation_history=history,
            )
            agent_results.append(result)
 
        # 4. Merge & generate final response
        return await self._merge(user_message, plan, agent_results)
 
    # ── Private helpers ───────────────────────────────────────────────
 
    @staticmethod
    def _format_catalog_summary(catalog: MainCatalog) -> str:
        lines = ["Available data sources:\n"]
        for sc in catalog.subcatalogs:
            lines.append(f"- catalog_id: {sc.catalog_id}")
            lines.append(f"  agent_id:   {sc.agent_id}")
            lines.append(f"  name:       {sc.name}")
            lines.append(f"  type:       {sc.database_type}")
            lines.append(f"  description: {sc.description}")
            lines.append(f"  tables: {', '.join(sc.table_names)}")
            lines.append("")
        return "\n".join(lines)
 
    async def _route(self, question: str, catalog_summary: str) -> ExecutionPlan:
        prompt = (
            f"{catalog_summary}\n"
            f"User question: {question}"
        )
        raw = await self._llm_complete(
            [
                {"role": "system", "content": ROUTING_SYSTEM},
                {"role": "user", "content": prompt},
            ]
        )
        return self._parse_plan(raw)
 
    async def _merge(
        self,
        original_question: str,
        plan: ExecutionPlan,
        results: List[Dict[str, Any]],
    ) -> str:
        # Build a structured summary for the merge LLM call
        parts = [f"User question: {original_question}\n"]
        parts.append(f"Routing reasoning: {plan.reasoning}\n")
 
        for res in results:
            agent = res.get("agent", "unknown")
            parts.append(f"\n--- Result from agent: {agent} ---")
            if res.get("error"):
                parts.append(f"Error: {res['error']}")
                continue
            parts.append(f"Sub-question: {res.get('question', '')}")
            parts.append(f"SQL reasoning: {res.get('reasoning', '')}")
            parts.append(f"Narrative: {res.get('narrative', '')}")
            if res.get("columns"):
                table_rows = res.get("data", [])[:20]
                header = " | ".join(str(c) for c in res["columns"])
                sep = " | ".join("---" for _ in res["columns"])
                rows_str = "\n".join(
                    " | ".join(str(v) for v in row) for row in table_rows
                )
                parts.append(f"\nData ({res.get('row_count', 0)} total rows):")
                parts.append(f"| {header} |")
                parts.append(f"| {sep} |")
                for row in table_rows:
                    parts.append("| " + " | ".join(str(v) for v in row) + " |")
 
        summary = "\n".join(parts)
 
        try:
            response = await self._ollama.chat(
                model=OLLAMA_MODEL,
                messages=[
                    {"role": "system", "content": MERGE_SYSTEM},
                    {"role": "user", "content": summary},
                ],
                options={"temperature": 0.3, "num_predict": 2048},
            )
            return response["message"]["content"]
        except Exception as exc:
            logger.error("Merge LLM call failed: %s", exc)
            # Fallback: concatenate narratives
            narratives = [
                r.get("narrative", "") for r in results if r.get("narrative")
            ]
            return "\n\n".join(narratives) if narratives else "No data found."
 
    async def _llm_complete(self, messages: List[Dict]) -> str:
        response = await self._ollama.chat(
            model=OLLAMA_MODEL,
            messages=messages,
            options={"temperature": 0.1, "num_predict": 1024},
        )
        return response["message"]["content"]
 
    @staticmethod
    def _parse_plan(raw: str) -> ExecutionPlan:
        cleaned = raw.strip()
        for fence in ("```json", "```"):
            if cleaned.startswith(fence):
                cleaned = cleaned[len(fence):]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
        try:
            data = json.loads(cleaned)
            steps = [PlanStep(**s) for s in data.get("steps", [])]
            return ExecutionPlan(
                steps=steps,
                reasoning=data.get("reasoning", ""),
            )
        except Exception as exc:
            logger.error("Failed to parse plan: %s | raw: %s", exc, raw[:300])
            return ExecutionPlan(steps=[], reasoning=f"Parse error: {exc}")
