# 🧠 Multi-Agent BI Platform

A production-ready, containerised **multi-agent Business Intelligence platform** where users chat naturally in **Open WebUI** and agents automatically query the right databases using **Text2SQL**.

```
User (Open WebUI)
    │
    ▼
Agent Gateway  ──── OpenMetadata (main catalog)
    │                      │
    ▼                      ▼
Orchestrator ─── subcatalog-postgres   subcatalog-clickhouse
    │                      │                      │
    ├──────────────────────┤                      │
    │                      │                      │
    ▼                      ▼                      ▼
PostgresAgent        PostgreSQL             ClickHouseAgent ── ClickHouse
(sales_db)                                 (analytics_db)
```

---

## 🗂 Architecture Overview

| Component | Role |
|-----------|------|
| **Open WebUI** | Chat interface for end users (`:3000`) |
| **Agent Gateway** | FastAPI app, OpenAI-compatible endpoint (`:8000`) |
| **Orchestrator Agent** | Reads main catalog, routes to sub-agents |
| **PostgreSQL Agent** | Text2SQL → `sales_db` (customers, orders, products) |
| **ClickHouse Agent** | Text2SQL → `analytics_db` (sessions, campaigns, KPIs) |
| **OpenMetadata** | Data catalog with 1 main + 2 sub-catalogs (`:8585`) |
| **Ollama** | Local LLM inference (`:11434`) |

### Data Catalog hierarchy

```
Main Catalog (OpenMetadata)
├── subcatalog-postgres      ← PostgreSQL schemas / tables
│     customers, products, orders, order_items, sales_reps
│     views: v_order_summary, v_product_sales
└── subcatalog-clickhouse    ← ClickHouse schemas / tables
      web_sessions, page_events, ad_campaigns,
      daily_kpis, product_funnel
```

---

## 🚀 Quick Start

### Prerequisites

- Docker ≥ 24 and Docker Compose v2
- 16 GB RAM recommended (OpenMetadata + Ollama + databases)
- 20 GB free disk space

### 1. Clone and start

```bash
git clone <repo-url> bi-platform
cd bi-platform

# Start everything (builds agents, pulls llama3.2 ~2 GB)
make up
```

### 2. Open the chat interface

Navigate to **http://localhost:3000** in your browser.

On first launch Open WebUI will ask you to create an admin account. After that, select **"bi-assistant"** from the model dropdown.

### 3. Chat with your data

Try these example questions:

```
"What are our top 5 products by total revenue?"
"Show me total sales per country in 2024"
"Which marketing campaign had the best ROI?"
"What is the bounce rate by device type?"
"Compare revenue from Corporate vs Consumer customers"
"Which sales rep closed the most deals?"
"Show me the product funnel conversion rates"
"How many sessions came from paid vs organic in Germany?"
```

---

## 🛠 Service Endpoints

| Service | URL | Credentials |
|---------|-----|-------------|
| Open WebUI | http://localhost:3000 | (create on first run) |
| Agent Gateway API | http://localhost:8000/docs | – |
| OpenMetadata UI | http://localhost:8585 | admin / admin |
| OM Ingestion (Airflow) | http://localhost:8080 | admin / admin |
| PostgreSQL | localhost:5432 | bi_user / bi_pass |
| ClickHouse HTTP | http://localhost:8123 | bi_user / bi_pass |

---

## 🔍 Agent Pipeline (detailed)

```
1. User sends message to Open WebUI
2. WebUI POSTs to Gateway /v1/chat/completions
3. Orchestrator fetches Main Catalog (OpenMetadata or static fallback)
4. Orchestrator LLM prompt:
      "Given these data sources, which ones answer the question?"
      → returns ExecutionPlan (list of PlanSteps)
5. For each PlanStep:
   a. Fetch full SubCatalog schema (table + column definitions)
   b. Dispatch to specialist agent (Postgres or ClickHouse)
   c. Agent LLM prompt:
         "Given this schema, write a SQL query for: <sub-question>"
         → returns {"sql": "...", "reasoning": "..."}
   d. Execute SQL against the real database
   e. Agent LLM narrates results in plain English
6. Orchestrator merges all results
7. Final LLM call synthesises a unified business-friendly answer
8. Markdown response streamed back to Open WebUI
```

---

## 🗄 Database Schemas

### PostgreSQL · `sales_db`

| Table | Description |
|-------|-------------|
| `customers` | 12 customers (Spain, Germany, France, USA, Italy, Japan, Korea, Brazil, Czech Republic) |
| `products` | 12 SKUs: laptops, phones, tablets, furniture, accessories, software |
| `orders` | 20 orders (Jan–Aug 2024) |
| `order_items` | ~50 line items |
| `sales_reps` | 4 reps covering EMEA, APAC, AMER |
| `v_order_summary` | Joined view: orders + customers + reps |
| `v_product_sales` | Aggregated product revenue and margin |

### ClickHouse · `analytics_db`

| Table | Description |
|-------|-------------|
| `web_sessions` | 15 browser sessions with device, country, source |
| `page_events` | 20 events (pageview, click, add_to_cart, purchase) |
| `ad_campaigns` | 8 campaigns across Google, Meta, LinkedIn, Email |
| `daily_kpis` | Pre-aggregated KPIs by date / country / channel |
| `product_funnel` | views → add_to_cart → checkout → purchase |

---

## ⚙️ Configuration

Environment variables in `docker-compose.yml` (agent gateway):

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_MODEL` | `llama3.2` | Ollama model to use |
| `POSTGRES_DSN` | see compose | PostgreSQL connection string |
| `CLICKHOUSE_HOST` | `clickhouse` | ClickHouse hostname |
| `OPENMETADATA_URL` | `http://openmetadata:8585/api/v1` | OM API URL |
| `LOG_LEVEL` | `INFO` | Logging verbosity |

### Using a different LLM

Edit the `OLLAMA_MODEL` environment variable in `docker-compose.yml`:

```yaml
OLLAMA_MODEL: mistral        # lighter, faster
OLLAMA_MODEL: llama3.1:70b   # more capable (needs more RAM)
OLLAMA_MODEL: codellama      # code-focused
```

Then run `make pull-model OLLAMA_MODEL=mistral`.

---

## 🔧 Development

```bash
# Rebuild only the agent gateway (fast iteration)
make rebuild

# View agent logs
make logs-agents

# Test individual agents
make test-pg
make test-ch

# Inspect the catalog
make catalog

# Register catalogs in OpenMetadata
make bootstrap-om
```

### Running agents locally (outside Docker)

```bash
pip install -r requirements.txt

export POSTGRES_DSN="postgresql://bi_user:bi_pass@localhost:5432/sales_db"
export CLICKHOUSE_HOST=localhost
export OLLAMA_URL=http://localhost:11434
export PYTHONPATH=.

python gateway.py
```

---

## 📁 Project Structure

```
bi-platform/
├── docker-compose.yml          # Full stack definition
├── Makefile                    # Convenience commands
├── requirements.txt            # Python dependencies
│
├── agents/
│   ├── models.py               # Pydantic data models
│   ├── orchestrator.py         # Central routing agent
│   ├── postgres_agent.py       # PostgreSQL Text2SQL agent
│   └── clickhouse_agent.py     # ClickHouse Text2SQL agent
│
├── catalog/
│   ├── openmetadata_client.py  # OM REST client + static fallback
│   └── bootstrap.py            # One-time OM catalog registration
│
├── gateway.py                  # FastAPI OpenAI-compatible server
│
├── docker/
│   └── Dockerfile.agents       # Agent gateway container
│
└── scripts/
    ├── init_postgres.sql        # PostgreSQL schema + dummy data
    └── init_clickhouse.sql      # ClickHouse schema + dummy data
```

---

## 🔒 Security Notes

This is a **development / demo deployment**. For production:

- Change all default passwords in `docker-compose.yml`
- Enable OpenMetadata JWT authentication
- Restrict the CORS policy in `gateway.py`
- Use read-only database users for the agents
- Enable TLS for all services
- Store secrets in a vault (not environment variables)

---

## 🤝 Extending the Platform

### Adding a new data source

1. Add a database service to `docker-compose.yml`
2. Create an init SQL script in `scripts/`
3. Implement a new agent class (copy `postgres_agent.py`)
4. Add the agent to `gateway.py` lifespan and `_agents` dict in `orchestrator.py`
5. Add a `SubCatalog` entry to `openmetadata_client.py` static fallback
6. Register in OpenMetadata via `bootstrap.py`
