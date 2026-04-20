"""
bi_platform/catalog/openmetadata_client.py

Wraps the OpenMetadata REST API.
Falls back to a bundled static catalog when OM is unavailable so the
agents still work during a fresh deployment.
"""
from __future__ import annotations

import logging
import os
from typing import List, Optional

import httpx

from agents.models import (
    ColumnSchema,
    MainCatalog,
    SubCatalog,
    SubCatalogSummary,
    TableSchema,
)

logger = logging.getLogger(__name__)

OM_URL = os.getenv("OPENMETADATA_URL", "http://openmetadata:8585/api/v1")
OM_JWT = os.getenv("OPENMETADATA_JWT", "")


# ── Static fallback catalog ───────────────────────────────────────────────
#  This mirrors the schema created by the SQL init scripts.
#  Updated in bootstrap.py after OM is live.

STATIC_POSTGRES_SUBCATALOG = SubCatalog(
    catalog_id="subcatalog-postgres",
    name="Sales Operational Database",
    description=(
        "Transactional PostgreSQL database containing CRM / order management "
        "data: customers, products, orders, order items, sales reps."
    ),
    database_type="postgresql",
    agent_id="postgres_agent",
    tags=["sales", "crm", "transactional", "postgresql"],
    tables=[
        TableSchema(
            name="customers",
            description="Customer master data",
            row_count_approx=12,
            columns=[
                ColumnSchema(name="customer_id",  data_type="integer",     nullable=False, is_primary_key=True),
                ColumnSchema(name="first_name",   data_type="varchar(50)", nullable=False),
                ColumnSchema(name="last_name",    data_type="varchar(50)", nullable=False),
                ColumnSchema(name="email",        data_type="varchar(100)",nullable=False),
                ColumnSchema(name="country",      data_type="varchar(50)", nullable=False),
                ColumnSchema(name="city",         data_type="varchar(50)"),
                ColumnSchema(name="segment",      data_type="varchar(20)", description="Consumer | Corporate | SMB"),
                ColumnSchema(name="created_at",   data_type="timestamp"),
            ],
        ),
        TableSchema(
            name="products",
            description="Product catalogue with pricing",
            row_count_approx=12,
            columns=[
                ColumnSchema(name="product_id",  data_type="integer",      nullable=False, is_primary_key=True),
                ColumnSchema(name="sku",         data_type="varchar(30)",  nullable=False),
                ColumnSchema(name="name",        data_type="varchar(100)", nullable=False),
                ColumnSchema(name="category",    data_type="varchar(50)",  nullable=False),
                ColumnSchema(name="subcategory", data_type="varchar(50)"),
                ColumnSchema(name="unit_price",  data_type="numeric(10,2)",nullable=False),
                ColumnSchema(name="cost_price",  data_type="numeric(10,2)",nullable=False),
                ColumnSchema(name="stock_qty",   data_type="integer"),
            ],
        ),
        TableSchema(
            name="orders",
            description="Customer orders",
            row_count_approx=20,
            columns=[
                ColumnSchema(name="order_id",         data_type="integer",      nullable=False, is_primary_key=True),
                ColumnSchema(name="customer_id",      data_type="integer",       is_foreign_key=True, references="customers.customer_id"),
                ColumnSchema(name="order_date",       data_type="date",          nullable=False),
                ColumnSchema(name="status",           data_type="varchar(20)",   description="pending | processing | shipped | delivered | cancelled"),
                ColumnSchema(name="total_amount",     data_type="numeric(12,2)"),
                ColumnSchema(name="shipping_country", data_type="varchar(50)"),
            ],
        ),
        TableSchema(
            name="order_items",
            description="Line items per order",
            row_count_approx=50,
            columns=[
                ColumnSchema(name="item_id",      data_type="integer",      nullable=False, is_primary_key=True),
                ColumnSchema(name="order_id",     data_type="integer",      is_foreign_key=True, references="orders.order_id"),
                ColumnSchema(name="product_id",   data_type="integer",      is_foreign_key=True, references="products.product_id"),
                ColumnSchema(name="quantity",     data_type="integer",      nullable=False),
                ColumnSchema(name="unit_price",   data_type="numeric(10,2)",nullable=False),
                ColumnSchema(name="discount_pct", data_type="numeric(5,2)"),
            ],
        ),
        TableSchema(
            name="sales_reps",
            description="Sales representatives and their quotas",
            row_count_approx=4,
            columns=[
                ColumnSchema(name="rep_id",    data_type="integer",      nullable=False, is_primary_key=True),
                ColumnSchema(name="name",      data_type="varchar(100)", nullable=False),
                ColumnSchema(name="region",    data_type="varchar(50)",  nullable=False, description="EMEA | APAC | AMER"),
                ColumnSchema(name="hire_date", data_type="date",         nullable=False),
                ColumnSchema(name="quota_usd", data_type="numeric(12,2)"),
            ],
        ),
        TableSchema(
            name="v_order_summary",
            description="View: orders joined with customers and reps",
            columns=[
                ColumnSchema(name="order_id",          data_type="integer"),
                ColumnSchema(name="order_date",        data_type="date"),
                ColumnSchema(name="status",            data_type="varchar(20)"),
                ColumnSchema(name="customer_name",     data_type="text"),
                ColumnSchema(name="customer_country",  data_type="varchar(50)"),
                ColumnSchema(name="segment",           data_type="varchar(20)"),
                ColumnSchema(name="rep_name",          data_type="varchar(100)"),
                ColumnSchema(name="region",            data_type="varchar(50)"),
                ColumnSchema(name="total_amount",      data_type="numeric(12,2)"),
            ],
        ),
        TableSchema(
            name="v_product_sales",
            description="View: product-level sales and margin",
            columns=[
                ColumnSchema(name="product_id",      data_type="integer"),
                ColumnSchema(name="sku",             data_type="varchar(30)"),
                ColumnSchema(name="product_name",    data_type="text"),
                ColumnSchema(name="category",        data_type="varchar(50)"),
                ColumnSchema(name="subcategory",     data_type="varchar(50)"),
                ColumnSchema(name="total_units_sold",data_type="numeric"),
                ColumnSchema(name="total_revenue",   data_type="numeric"),
                ColumnSchema(name="total_margin",    data_type="numeric"),
            ],
        ),
    ],
)

STATIC_CLICKHOUSE_SUBCATALOG = SubCatalog(
    catalog_id="subcatalog-clickhouse",
    name="Web & Marketing Analytics Database",
    description=(
        "OLAP ClickHouse database storing web session events, ad campaign "
        "performance, daily KPI roll-ups, and product funnel metrics."
    ),
    database_type="clickhouse",
    agent_id="clickhouse_agent",
    tags=["analytics", "marketing", "web", "clickhouse", "olap"],
    tables=[
        TableSchema(
            name="web_sessions",
            description="One row per browser session",
            row_count_approx=15,
            columns=[
                ColumnSchema(name="session_id",    data_type="String",   nullable=False, is_primary_key=True),
                ColumnSchema(name="user_id",       data_type="Nullable(String)"),
                ColumnSchema(name="started_at",    data_type="DateTime",  nullable=False),
                ColumnSchema(name="ended_at",      data_type="Nullable(DateTime)"),
                ColumnSchema(name="duration_secs", data_type="Nullable(UInt32)"),
                ColumnSchema(name="country",       data_type="LowCardinality(String)"),
                ColumnSchema(name="device_type",   data_type="LowCardinality(String)", description="desktop | mobile | tablet"),
                ColumnSchema(name="browser",       data_type="LowCardinality(String)"),
                ColumnSchema(name="source",        data_type="LowCardinality(String)", description="organic | paid | referral | direct | social | email"),
                ColumnSchema(name="campaign",      data_type="Nullable(String)"),
                ColumnSchema(name="landing_page",  data_type="String"),
                ColumnSchema(name="page_views",    data_type="UInt16"),
                ColumnSchema(name="is_bounce",     data_type="UInt8", description="1 if session bounced"),
            ],
        ),
        TableSchema(
            name="page_events",
            description="Individual page / interaction events",
            row_count_approx=20,
            columns=[
                ColumnSchema(name="event_id",   data_type="String",   nullable=False, is_primary_key=True),
                ColumnSchema(name="session_id", data_type="String",   is_foreign_key=True, references="web_sessions.session_id"),
                ColumnSchema(name="event_type", data_type="LowCardinality(String)", description="pageview | click | form_submit | add_to_cart | purchase"),
                ColumnSchema(name="page_url",   data_type="String"),
                ColumnSchema(name="referrer",   data_type="Nullable(String)"),
                ColumnSchema(name="event_at",   data_type="DateTime"),
                ColumnSchema(name="product_id", data_type="Nullable(Int32)"),
                ColumnSchema(name="revenue",    data_type="Nullable(Float64)"),
                ColumnSchema(name="country",    data_type="LowCardinality(String)"),
            ],
        ),
        TableSchema(
            name="ad_campaigns",
            description="Advertising campaign metadata and aggregated metrics",
            row_count_approx=8,
            columns=[
                ColumnSchema(name="campaign_id",   data_type="String",  nullable=False, is_primary_key=True),
                ColumnSchema(name="campaign_name", data_type="String"),
                ColumnSchema(name="channel",       data_type="LowCardinality(String)", description="google | meta | linkedin | tiktok | email | instagram"),
                ColumnSchema(name="start_date",    data_type="Date"),
                ColumnSchema(name="end_date",      data_type="Nullable(Date)"),
                ColumnSchema(name="budget_usd",    data_type="Float64"),
                ColumnSchema(name="impressions",   data_type="UInt64"),
                ColumnSchema(name="clicks",        data_type="UInt64"),
                ColumnSchema(name="conversions",   data_type="UInt32"),
                ColumnSchema(name="spend_usd",     data_type="Float64"),
            ],
        ),
        TableSchema(
            name="daily_kpis",
            description="Pre-aggregated daily KPIs by country and channel",
            row_count_approx=12,
            columns=[
                ColumnSchema(name="kpi_date",         data_type="Date"),
                ColumnSchema(name="country",          data_type="LowCardinality(String)"),
                ColumnSchema(name="channel",          data_type="LowCardinality(String)"),
                ColumnSchema(name="sessions",         data_type="UInt32"),
                ColumnSchema(name="new_users",        data_type="UInt32"),
                ColumnSchema(name="returning_users",  data_type="UInt32"),
                ColumnSchema(name="page_views",       data_type="UInt32"),
                ColumnSchema(name="bounce_rate",      data_type="Float32"),
                ColumnSchema(name="avg_session_dur",  data_type="Float32", description="seconds"),
                ColumnSchema(name="conversions",      data_type="UInt32"),
                ColumnSchema(name="revenue_usd",      data_type="Float64"),
            ],
        ),
        TableSchema(
            name="product_funnel",
            description="Product conversion funnel by date",
            row_count_approx=12,
            columns=[
                ColumnSchema(name="funnel_date",  data_type="Date"),
                ColumnSchema(name="product_id",   data_type="Int32"),
                ColumnSchema(name="product_name", data_type="String"),
                ColumnSchema(name="category",     data_type="LowCardinality(String)"),
                ColumnSchema(name="views",        data_type="UInt32"),
                ColumnSchema(name="add_to_carts", data_type="UInt32"),
                ColumnSchema(name="checkouts",    data_type="UInt32"),
                ColumnSchema(name="purchases",    data_type="UInt32"),
            ],
        ),
    ],
)


# ── Client ────────────────────────────────────────────────────────────────

class OpenMetadataClient:
    """
    Thin async client for the OpenMetadata REST API v1.
    Falls back to the static catalog if OM is unreachable.
    """

    def __init__(
        self,
        base_url: str = OM_URL,
        jwt_token: str = OM_JWT,
        timeout: float = 10.0,
    ) -> None:
        headers = {"Content-Type": "application/json"}
        if jwt_token:
            headers["Authorization"] = f"Bearer {jwt_token}"
        self._client = httpx.AsyncClient(
            base_url=base_url, headers=headers, timeout=timeout
        )
        self._available: Optional[bool] = None

    async def _is_available(self) -> bool:
        if self._available is not None:
            return self._available
        try:
            r = await self._client.get("/system/config/jwks")
            self._available = r.status_code < 500
        except Exception:
            self._available = False
        return self._available

    # ── Public API ────────────────────────────────────────────────────

    async def get_main_catalog(self) -> MainCatalog:
        """Return a lightweight listing of all sub-catalogs."""
        if not await self._is_available():
            logger.warning("OpenMetadata unavailable – using static catalog")
            return self._static_main_catalog()
        try:
            resp = await self._client.get(
                "/databases",
                params={"fields": "tables", "limit": 100},
            )
            resp.raise_for_status()
            return self._parse_main_catalog(resp.json())
        except Exception as exc:
            logger.error("OM get_main_catalog failed: %s", exc)
            return self._static_main_catalog()

    async def get_subcatalog(self, catalog_id: str) -> Optional[SubCatalog]:
        """Return the full schema for a specific sub-catalog."""
        if not await self._is_available():
            return self._static_subcatalog(catalog_id)
        try:
            resp = await self._client.get(
                f"/databases/name/{catalog_id}",
                params={"fields": "tables,columns"},
            )
            resp.raise_for_status()
            return self._parse_subcatalog(resp.json(), catalog_id)
        except Exception as exc:
            logger.error("OM get_subcatalog(%s) failed: %s", catalog_id, exc)
            return self._static_subcatalog(catalog_id)

    async def register_subcatalog(self, sub: SubCatalog) -> bool:
        """Register (or update) a sub-catalog in OpenMetadata."""
        if not await self._is_available():
            logger.info("OM unavailable – skipping registration for %s", sub.catalog_id)
            return False
        try:
            payload = {
                "name": sub.catalog_id,
                "displayName": sub.name,
                "description": sub.description,
                "serviceType": sub.database_type.upper(),
                "tags": [{"tagFQN": t} for t in sub.tags],
            }
            resp = await self._client.put("/databases", json=payload)
            return resp.status_code in (200, 201)
        except Exception as exc:
            logger.error("OM register failed: %s", exc)
            return False

    async def aclose(self) -> None:
        await self._client.aclose()

    # ── Parsers ───────────────────────────────────────────────────────

    def _parse_main_catalog(self, data: dict) -> MainCatalog:
        summaries = []
        for db in data.get("data", []):
            summaries.append(
                SubCatalogSummary(
                    catalog_id=db.get("name", ""),
                    name=db.get("displayName", db.get("name", "")),
                    description=db.get("description", ""),
                    database_type=db.get("serviceType", "").lower(),
                    agent_id=db.get("name", ""),
                    table_names=[
                        t.get("name", "") for t in db.get("tables", [])
                    ],
                )
            )
        return MainCatalog(subcatalogs=summaries)

    def _parse_subcatalog(self, data: dict, catalog_id: str) -> SubCatalog:
        tables = []
        for t in data.get("tables", []):
            cols = [
                ColumnSchema(
                    name=c["name"],
                    data_type=c.get("dataType", "unknown"),
                    nullable=c.get("constraint") != "NOT_NULL",
                    description=c.get("description"),
                )
                for c in t.get("columns", [])
            ]
            tables.append(
                TableSchema(name=t["name"], description=t.get("description"), columns=cols)
            )
        return SubCatalog(
            catalog_id=catalog_id,
            name=data.get("displayName", catalog_id),
            description=data.get("description", ""),
            database_type=data.get("serviceType", "").lower(),
            agent_id=catalog_id,
            tables=tables,
        )

    # ── Static fallback helpers ───────────────────────────────────────

    @staticmethod
    def _static_main_catalog() -> MainCatalog:
        pg = STATIC_POSTGRES_SUBCATALOG
        ch = STATIC_CLICKHOUSE_SUBCATALOG
        return MainCatalog(
            subcatalogs=[
                SubCatalogSummary(
                    catalog_id=pg.catalog_id,
                    name=pg.name,
                    description=pg.description,
                    database_type=pg.database_type,
                    agent_id=pg.agent_id,
                    table_names=[t.name for t in pg.tables],
                    tags=pg.tags,
                ),
                SubCatalogSummary(
                    catalog_id=ch.catalog_id,
                    name=ch.name,
                    description=ch.description,
                    database_type=ch.database_type,
                    agent_id=ch.agent_id,
                    table_names=[t.name for t in ch.tables],
                    tags=ch.tags,
                ),
            ]
        )

    @staticmethod
    def _static_subcatalog(catalog_id: str) -> Optional[SubCatalog]:
        if catalog_id == STATIC_POSTGRES_SUBCATALOG.catalog_id:
            return STATIC_POSTGRES_SUBCATALOG
        if catalog_id == STATIC_CLICKHOUSE_SUBCATALOG.catalog_id:
            return STATIC_CLICKHOUSE_SUBCATALOG
        return None
