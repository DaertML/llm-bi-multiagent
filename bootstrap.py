"""
bi_platform/catalog/bootstrap.py

Registers the two sub-catalogs in OpenMetadata after the server is live.
Run once at startup (called by the gateway), or manually:
  python -m catalog.bootstrap
"""
from __future__ import annotations

import asyncio
import logging
import os

import httpx

logger = logging.getLogger(__name__)

OM_URL = os.getenv("OPENMETADATA_URL", "http://openmetadata:8585/api/v1")
OM_ADMIN_USER = "admin"
OM_ADMIN_PASS = "admin"


async def get_jwt_token() -> str:
    """Authenticate with OM and return a JWT bearer token."""
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{OM_URL}/users/login",
            json={"email": f"{OM_ADMIN_USER}@open-metadata.org", "password": OM_ADMIN_PASS},
            timeout=15,
        )
        if resp.status_code == 200:
            return resp.json().get("accessToken", "")
    return ""


async def create_database_service(
    client: httpx.AsyncClient,
    service_name: str,
    service_type: str,  # "Postgres" | "ClickHouse"
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
) -> str | None:
    """Create a DatabaseService in OM and return its ID."""
    payload = {
        "name": service_name,
        "serviceType": service_type,
        "connection": {
            "config": {
                "type": service_type,
                "hostPort": f"{host}:{port}",
                "username": user,
                "password": password,
                "database": database,
            }
        },
    }
    resp = await client.put(f"{OM_URL}/services/databaseServices", json=payload)
    if resp.status_code in (200, 201):
        return resp.json().get("id")
    logger.warning("Failed to create service %s: %s", service_name, resp.text[:200])
    return None


async def create_database(
    client: httpx.AsyncClient,
    service_id: str,
    db_name: str,
    display_name: str,
    description: str,
) -> str | None:
    payload = {
        "name": db_name,
        "displayName": display_name,
        "description": description,
        "service": {"id": service_id, "type": "databaseService"},
    }
    resp = await client.put(f"{OM_URL}/databases", json=payload)
    if resp.status_code in (200, 201):
        return resp.json().get("id")
    logger.warning("Failed to create database %s: %s", db_name, resp.text[:200])
    return None


async def create_schema(
    client: httpx.AsyncClient,
    database_id: str,
    schema_name: str,
) -> str | None:
    payload = {
        "name": schema_name,
        "database": {"id": database_id, "type": "database"},
    }
    resp = await client.put(f"{OM_URL}/databaseSchemas", json=payload)
    if resp.status_code in (200, 201):
        return resp.json().get("id")
    return None


async def create_table(
    client: httpx.AsyncClient,
    schema_id: str,
    table_name: str,
    description: str,
    columns: list,
) -> bool:
    payload = {
        "name": table_name,
        "description": description,
        "databaseSchema": {"id": schema_id, "type": "databaseSchema"},
        "columns": columns,
    }
    resp = await client.put(f"{OM_URL}/tables", json=payload)
    return resp.status_code in (200, 201)


async def bootstrap() -> None:
    """Main bootstrap entrypoint."""
    logger.info("OpenMetadata bootstrap: acquiring JWT …")
    token = await get_jwt_token()
    if not token:
        logger.warning("Could not get OM JWT – skipping bootstrap")
        return

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(headers=headers, timeout=30) as client:
        # ── PostgreSQL service ────────────────────────────────────────
        logger.info("Registering PostgreSQL service …")
        pg_service_id = await create_database_service(
            client,
            service_name="bi-postgres",
            service_type="Postgres",
            host=os.getenv("POSTGRES_HOST", "postgres"),
            port=5432,
            database="sales_db",
            user="bi_user",
            password="bi_pass",
        )
        if pg_service_id:
            pg_db_id = await create_database(
                client, pg_service_id,
                db_name="subcatalog-postgres",
                display_name="Sales Operational Database",
                description=(
                    "Transactional PostgreSQL database containing CRM / order management "
                    "data: customers, products, orders, order items, sales reps."
                ),
            )
            if pg_db_id:
                pg_schema_id = await create_schema(client, pg_db_id, "public")
                if pg_schema_id:
                    await _register_postgres_tables(client, pg_schema_id)
                    logger.info("PostgreSQL catalog registered ✓")

        # ── ClickHouse service ────────────────────────────────────────
        logger.info("Registering ClickHouse service …")
        ch_service_id = await create_database_service(
            client,
            service_name="bi-clickhouse",
            service_type="ClickHouse",
            host=os.getenv("CLICKHOUSE_HOST", "clickhouse"),
            port=8123,
            database="analytics_db",
            user="bi_user",
            password="bi_pass",
        )
        if ch_service_id:
            ch_db_id = await create_database(
                client, ch_service_id,
                db_name="subcatalog-clickhouse",
                display_name="Web & Marketing Analytics Database",
                description=(
                    "OLAP ClickHouse database storing web session events, "
                    "ad campaign performance, daily KPI roll-ups, and product funnel metrics."
                ),
            )
            if ch_db_id:
                ch_schema_id = await create_schema(client, ch_db_id, "analytics_db")
                if ch_schema_id:
                    await _register_clickhouse_tables(client, ch_schema_id)
                    logger.info("ClickHouse catalog registered ✓")

    logger.info("OpenMetadata bootstrap complete.")


# ── Table definitions for OM registration ────────────────────────────────

async def _register_postgres_tables(
    client: httpx.AsyncClient, schema_id: str
) -> None:
    tables = [
        ("customers", "Customer master data", [
            {"name": "customer_id", "dataType": "INT", "description": "Primary key"},
            {"name": "first_name",  "dataType": "VARCHAR"},
            {"name": "last_name",   "dataType": "VARCHAR"},
            {"name": "email",       "dataType": "VARCHAR"},
            {"name": "country",     "dataType": "VARCHAR"},
            {"name": "city",        "dataType": "VARCHAR"},
            {"name": "segment",     "dataType": "VARCHAR", "description": "Consumer | Corporate | SMB"},
            {"name": "created_at",  "dataType": "TIMESTAMP"},
        ]),
        ("products", "Product catalogue with pricing", [
            {"name": "product_id",  "dataType": "INT"},
            {"name": "sku",         "dataType": "VARCHAR"},
            {"name": "name",        "dataType": "VARCHAR"},
            {"name": "category",    "dataType": "VARCHAR"},
            {"name": "subcategory", "dataType": "VARCHAR"},
            {"name": "unit_price",  "dataType": "NUMERIC"},
            {"name": "cost_price",  "dataType": "NUMERIC"},
            {"name": "stock_qty",   "dataType": "INT"},
        ]),
        ("orders", "Customer orders", [
            {"name": "order_id",         "dataType": "INT"},
            {"name": "customer_id",      "dataType": "INT"},
            {"name": "order_date",       "dataType": "DATE"},
            {"name": "status",           "dataType": "VARCHAR"},
            {"name": "total_amount",     "dataType": "NUMERIC"},
            {"name": "shipping_country", "dataType": "VARCHAR"},
        ]),
        ("order_items", "Line items per order", [
            {"name": "item_id",      "dataType": "INT"},
            {"name": "order_id",     "dataType": "INT"},
            {"name": "product_id",   "dataType": "INT"},
            {"name": "quantity",     "dataType": "INT"},
            {"name": "unit_price",   "dataType": "NUMERIC"},
            {"name": "discount_pct", "dataType": "NUMERIC"},
        ]),
        ("sales_reps", "Sales representatives", [
            {"name": "rep_id",    "dataType": "INT"},
            {"name": "name",      "dataType": "VARCHAR"},
            {"name": "region",    "dataType": "VARCHAR"},
            {"name": "hire_date", "dataType": "DATE"},
            {"name": "quota_usd", "dataType": "NUMERIC"},
        ]),
    ]
    for name, desc, cols in tables:
        await create_table(client, schema_id, name, desc, cols)


async def _register_clickhouse_tables(
    client: httpx.AsyncClient, schema_id: str
) -> None:
    tables = [
        ("web_sessions", "One row per browser session", [
            {"name": "session_id",    "dataType": "VARCHAR"},
            {"name": "user_id",       "dataType": "VARCHAR"},
            {"name": "started_at",    "dataType": "DATETIME"},
            {"name": "ended_at",      "dataType": "DATETIME"},
            {"name": "duration_secs", "dataType": "INT"},
            {"name": "country",       "dataType": "VARCHAR"},
            {"name": "device_type",   "dataType": "VARCHAR"},
            {"name": "browser",       "dataType": "VARCHAR"},
            {"name": "source",        "dataType": "VARCHAR"},
            {"name": "campaign",      "dataType": "VARCHAR"},
            {"name": "landing_page",  "dataType": "VARCHAR"},
            {"name": "page_views",    "dataType": "INT"},
            {"name": "is_bounce",     "dataType": "INT"},
        ]),
        ("ad_campaigns", "Ad campaign metadata and metrics", [
            {"name": "campaign_id",   "dataType": "VARCHAR"},
            {"name": "campaign_name", "dataType": "VARCHAR"},
            {"name": "channel",       "dataType": "VARCHAR"},
            {"name": "start_date",    "dataType": "DATE"},
            {"name": "end_date",      "dataType": "DATE"},
            {"name": "budget_usd",    "dataType": "FLOAT"},
            {"name": "impressions",   "dataType": "BIGINT"},
            {"name": "clicks",        "dataType": "BIGINT"},
            {"name": "conversions",   "dataType": "INT"},
            {"name": "spend_usd",     "dataType": "FLOAT"},
        ]),
        ("daily_kpis", "Pre-aggregated daily KPIs", [
            {"name": "kpi_date",        "dataType": "DATE"},
            {"name": "country",         "dataType": "VARCHAR"},
            {"name": "channel",         "dataType": "VARCHAR"},
            {"name": "sessions",        "dataType": "INT"},
            {"name": "new_users",       "dataType": "INT"},
            {"name": "returning_users", "dataType": "INT"},
            {"name": "page_views",      "dataType": "INT"},
            {"name": "bounce_rate",     "dataType": "FLOAT"},
            {"name": "avg_session_dur", "dataType": "FLOAT"},
            {"name": "conversions",     "dataType": "INT"},
            {"name": "revenue_usd",     "dataType": "FLOAT"},
        ]),
        ("product_funnel", "Product conversion funnel", [
            {"name": "funnel_date",  "dataType": "DATE"},
            {"name": "product_id",   "dataType": "INT"},
            {"name": "product_name", "dataType": "VARCHAR"},
            {"name": "category",     "dataType": "VARCHAR"},
            {"name": "views",        "dataType": "INT"},
            {"name": "add_to_carts", "dataType": "INT"},
            {"name": "checkouts",    "dataType": "INT"},
            {"name": "purchases",    "dataType": "INT"},
        ]),
    ]
    for name, desc, cols in tables:
        await create_table(client, schema_id, name, desc, cols)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(bootstrap())
