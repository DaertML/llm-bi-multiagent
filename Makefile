# ─────────────────────────────────────────────────────────────────────────────
#  BI Platform Makefile
# ─────────────────────────────────────────────────────────────────────────────
.PHONY: help up down logs pull-model status clean rebuild
 
OLLAMA_MODEL ?= llama3.2
COMPOSE      := docker-compose
 
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'
 
# ── Lifecycle ─────────────────────────────────────────────────────────────
 
up: ## Start the full stack (Ollama must already be running on the host)
	@echo "  Checking host Ollama is reachable …"
	@curl -sf http://localhost:11434/api/tags > /dev/null \
		|| (echo "  ✗ Ollama not found at localhost:11434. Start it first: ollama serve" && exit 1)
	@echo "  ✓ Ollama reachable"
	$(COMPOSE) up -d --build
	@echo ""
	@echo "  ┌──────────────────────────────────────────────────────┐"
	@echo "  │  Open WebUI  →  http://localhost:3000                │"
	@echo "  │  Agent API   →  http://localhost:8000/docs           │"
	@echo "  │  OpenMetadata→  http://localhost:8585                │"
	@echo "  │  OM Ingestion→  http://localhost:8080                │"
	@echo "  │  PostgreSQL  →  localhost:5432                       │"
	@echo "  │  ClickHouse  →  localhost:8123 (HTTP)                │"
	@echo "  │  Ollama      →  host:11434 (external)                │"
	@echo "  └──────────────────────────────────────────────────────┘"
	@echo ""
 
down: ## Stop the stack
	$(COMPOSE) down
 
logs: ## Tail all logs
	$(COMPOSE) logs -f
 
logs-agents: ## Tail agent gateway logs
	$(COMPOSE) logs -f bi-agent-gateway
 
logs-om: ## Tail OpenMetadata logs
	$(COMPOSE) logs -f openmetadata
 
# ── Ollama (host) ─────────────────────────────────────────────────────────
 
pull-model: ## Pull a model on the HOST Ollama (make pull-model OLLAMA_MODEL=llama3.2)
	ollama pull $(OLLAMA_MODEL)
 
list-models: ## List models available on the HOST Ollama
	ollama list
 
check-ollama: ## Verify host Ollama is reachable from containers
	docker exec bi-agent-gateway curl -sf http://host.docker.internal:11434/api/tags \
		| python3 -m json.tool
 
# ── Status & debug ────────────────────────────────────────────────────────
 
status: ## Show container status
	$(COMPOSE) ps
 
health: ## Check gateway health
	curl -s http://localhost:8000/health | python3 -m json.tool
 
catalog: ## Dump the main catalog
	curl -s http://localhost:8000/debug/catalog | python3 -m json.tool
 
test-pg: ## Run a test query against the PostgreSQL agent
	curl -s -X POST http://localhost:8000/debug/postgres \
		-H "Content-Type: application/json" \
		-d '{"question": "What are the top 5 products by revenue?"}' \
		| python3 -m json.tool
 
test-ch: ## Run a test query against the ClickHouse agent
	curl -s -X POST http://localhost:8000/debug/clickhouse \
		-H "Content-Type: application/json" \
		-d '{"question": "Which marketing channel had the best conversion rate?"}' \
		| python3 -m json.tool
 
# ── Bootstrap ─────────────────────────────────────────────────────────────
 
bootstrap-om: ## Register catalogs in OpenMetadata (run after OM is up)
	docker exec bi-agent-gateway python -m catalog.bootstrap
 
# ── Maintenance ───────────────────────────────────────────────────────────
 
rebuild: ## Rebuild and restart the agent gateway only
	$(COMPOSE) up -d --build bi-agent-gateway
 
clean: ## Remove all containers and volumes
	$(COMPOSE) down -v --remove-orphans
	docker system prune -f
