-- ============================================================
--  ClickHouse · analytics_db  (OLAP / Event data)
-- ============================================================

CREATE DATABASE IF NOT EXISTS analytics_db;

-- Web sessions
CREATE TABLE IF NOT EXISTS analytics_db.web_sessions
(
    session_id      String,
    user_id         Nullable(String),
    started_at      DateTime,
    ended_at        Nullable(DateTime),
    duration_secs   Nullable(UInt32),
    country         LowCardinality(String),
    device_type     LowCardinality(String),   -- desktop | mobile | tablet
    browser         LowCardinality(String),
    source          LowCardinality(String),   -- organic | paid | referral | direct
    campaign        Nullable(String),
    landing_page    String,
    page_views      UInt16 DEFAULT 1,
    is_bounce       UInt8  DEFAULT 0
) ENGINE = MergeTree()
ORDER BY (started_at, country);

-- Page views / events
CREATE TABLE IF NOT EXISTS analytics_db.page_events
(
    event_id        String,
    session_id      String,
    event_type      LowCardinality(String),   -- pageview | click | form_submit | add_to_cart | purchase
    page_url        String,
    referrer        Nullable(String),
    event_at        DateTime,
    product_id      Nullable(Int32),
    revenue         Nullable(Float64),
    country         LowCardinality(String)
) ENGINE = MergeTree()
ORDER BY (event_at, event_type);

-- Ad campaigns
CREATE TABLE IF NOT EXISTS analytics_db.ad_campaigns
(
    campaign_id     String,
    campaign_name   String,
    channel         LowCardinality(String),   -- google | meta | linkedin | tiktok | email
    start_date      Date,
    end_date        Nullable(Date),
    budget_usd      Float64,
    impressions     UInt64,
    clicks          UInt64,
    conversions     UInt32,
    spend_usd       Float64
) ENGINE = MergeTree()
ORDER BY (start_date, channel);

-- Daily KPIs (pre-aggregated)
CREATE TABLE IF NOT EXISTS analytics_db.daily_kpis
(
    kpi_date        Date,
    country         LowCardinality(String),
    channel         LowCardinality(String),
    sessions        UInt32,
    new_users       UInt32,
    returning_users UInt32,
    page_views      UInt32,
    bounce_rate     Float32,
    avg_session_dur Float32,
    conversions     UInt32,
    revenue_usd     Float64
) ENGINE = MergeTree()
ORDER BY (kpi_date, country, channel);

-- Product funnel
CREATE TABLE IF NOT EXISTS analytics_db.product_funnel
(
    funnel_date     Date,
    product_id      Int32,
    product_name    String,
    category        LowCardinality(String),
    views           UInt32,
    add_to_carts    UInt32,
    checkouts       UInt32,
    purchases       UInt32
) ENGINE = MergeTree()
ORDER BY (funnel_date, product_id);

-- ── Dummy Data ─────────────────────────────

INSERT INTO analytics_db.web_sessions VALUES
('s-001','u-alice','2024-01-05 09:01:00','2024-01-05 09:14:23',803,'Spain','desktop','Chrome','organic',NULL,'/','7',0),
('s-002','u-bob','2024-01-05 10:30:00','2024-01-05 10:32:00',120,'Germany','mobile','Safari','paid','winter_sale','/products/laptops','2',1),
('s-003',NULL,'2024-01-06 14:00:00','2024-01-06 14:22:10',1330,'France','desktop','Firefox','referral',NULL,'/blog','5',0),
('s-004','u-david','2024-01-10 16:45:00','2024-01-10 17:10:00',1500,'USA','desktop','Chrome','paid','q1_corp','/solutions','9',0),
('s-005','u-eva','2024-01-12 11:00:00','2024-01-12 11:03:00',180,'Italy','mobile','Chrome','direct',NULL,'/products/phones','2',0),
('s-006','u-frank','2024-01-15 08:00:00','2024-01-15 08:28:00',1680,'Japan','desktop','Chrome','organic',NULL,'/','11',0),
('s-007','u-grace','2024-02-01 13:00:00','2024-02-01 13:12:00',720,'South Korea','tablet','Safari','paid','feb_promo','/products','4',0),
('s-008','u-hugo','2024-02-14 19:00:00','2024-02-14 19:08:30',510,'Brazil','mobile','Chrome','social','valentines','/products/phones','3',0),
('s-009','u-iris','2024-03-01 10:00:00','2024-03-01 10:35:00',2100,'Germany','desktop','Firefox','organic',NULL,'/products/laptops','13',0),
('s-010','u-jack','2024-03-10 15:00:00','2024-03-10 15:02:00',120,'USA','mobile','Safari','direct',NULL,'/',1,1),
('s-011','u-keiko','2024-04-05 09:30:00','2024-04-05 09:40:00',600,'Japan','desktop','Chrome','email','apr_newsletter','/products','5',0),
('s-012','u-lena','2024-04-20 12:00:00','2024-04-20 12:18:00',1080,'Czech Republic','desktop','Chrome','organic',NULL,'/products/monitors','7',0),
('s-013','u-alice','2024-05-01 14:30:00','2024-05-01 14:55:00',1500,'Spain','desktop','Chrome','direct',NULL,'/account','6',0),
('s-014','u-david','2024-06-03 11:00:00','2024-06-03 11:42:00',2520,'USA','desktop','Chrome','paid','summer_corp','/solutions/enterprise','15',0),
('s-015','u-bob','2024-07-10 09:00:00','2024-07-10 09:09:00',540,'Germany','mobile','Chrome','email','jul_newsletter','/products/furniture','4',0);

INSERT INTO analytics_db.page_events VALUES
('e-001','s-001','pageview','/',NULL,'2024-01-05 09:01:00',NULL,NULL,'Spain'),
('e-002','s-001','click','/products/laptops','/',  '2024-01-05 09:03:00',NULL,NULL,'Spain'),
('e-003','s-001','add_to_cart','/products/laptops',NULL,'2024-01-05 09:06:00',1,NULL,'Spain'),
('e-004','s-001','purchase','/checkout',NULL,'2024-01-05 09:13:00',1,2599.98,'Spain'),
('e-005','s-002','pageview','/products/laptops',NULL,'2024-01-05 10:30:00',1,NULL,'Germany'),
('e-006','s-002','pageview','/products/laptops',NULL,'2024-01-05 10:31:00',1,NULL,'Germany'),
('e-007','s-003','pageview','/blog',NULL,'2024-01-06 14:00:00',NULL,NULL,'France'),
('e-008','s-003','click','/products/phones','/blog','2024-01-06 14:05:00',3,NULL,'France'),
('e-009','s-003','add_to_cart','/products/phones',NULL,'2024-01-06 14:10:00',3,NULL,'France'),
('e-010','s-004','pageview','/solutions',NULL,'2024-01-10 16:45:00',NULL,NULL,'USA'),
('e-011','s-004','form_submit','/solutions/contact',NULL,'2024-01-10 16:58:00',NULL,NULL,'USA'),
('e-012','s-004','purchase','/checkout',NULL,'2024-01-10 17:08:00',1,3599.97,'USA'),
('e-013','s-006','pageview','/',NULL,'2024-01-15 08:00:00',NULL,NULL,'Japan'),
('e-014','s-006','purchase','/checkout',NULL,'2024-01-15 08:25:00',5,1849.98,'Japan'),
('e-015','s-009','pageview','/products/laptops',NULL,'2024-03-01 10:00:00',1,NULL,'Germany'),
('e-016','s-009','add_to_cart','/products/laptops',NULL,'2024-03-01 10:15:00',1,NULL,'Germany'),
('e-017','s-009','purchase','/checkout',NULL,'2024-03-01 10:32:00',1,2199.98,'Germany'),
('e-018','s-014','pageview','/solutions/enterprise',NULL,'2024-06-03 11:00:00',NULL,NULL,'USA'),
('e-019','s-014','form_submit','/solutions/enterprise',NULL,'2024-06-03 11:20:00',NULL,NULL,'USA'),
('e-020','s-014','purchase','/checkout',NULL,'2024-06-03 11:40:00',1,4799.96,'USA');

INSERT INTO analytics_db.ad_campaigns VALUES
('c-001','Winter Sale 2024','google','2024-01-01','2024-01-31',15000.00,450000,18000,320,12800.50),
('c-002','Q1 Corporate Push','linkedin','2024-01-15','2024-03-31',25000.00,180000,4500,210,22100.00),
('c-003','February Promo','meta','2024-02-01','2024-02-28',8000.00,320000,12000,180,7200.00),
('c-004','Valentine\'s Social','instagram','2024-02-10','2024-02-16',3000.00,95000,5200,45,2800.00),
('c-005','April Newsletter','email','2024-04-01','2024-04-30',500.00,12000,4800,85,480.00),
('c-006','Summer Corporate','google','2024-06-01','2024-06-30',20000.00,380000,15000,290,17500.00),
('c-007','July Newsletter','email','2024-07-01','2024-07-31',600.00,13500,5200,92,570.00),
('c-008','Back to School','meta','2024-08-01','2024-08-31',12000.00,420000,16800,240,10800.00);

INSERT INTO analytics_db.daily_kpis VALUES
('2024-01-05','Spain','organic',45,30,15,180,0.22,420.5,3,2850.50),
('2024-01-05','Germany','paid',30,25,5,90,0.45,210.3,1,1299.99),
('2024-01-10','USA','paid',55,40,15,275,0.18,680.2,5,5200.50),
('2024-01-15','Japan','organic',28,20,8,140,0.25,380.1,2,2100.00),
('2024-02-14','Brazil','social',32,28,4,96,0.38,290.5,1,799.99),
('2024-03-01','Germany','organic',65,42,23,390,0.20,520.8,4,3500.20),
('2024-04-05','Japan','email',18,12,6,90,0.28,380.4,1,1200.00),
('2024-04-20','Czech Republic','organic',22,18,4,110,0.32,440.5,1,599.99),
('2024-06-03','USA','paid',80,55,25,480,0.15,750.5,6,6500.30),
('2024-07-10','Germany','email',25,15,10,100,0.40,320.3,1,450.00),
('2024-08-02','Italy','organic',20,16,4,80,0.35,280.2,1,549.99),
('2024-08-20','Brazil','direct',15,10,5,60,0.40,220.1,1,199.99);

INSERT INTO analytics_db.product_funnel VALUES
('2024-01-01',1,'ProBook 15 Laptop','Electronics',850,420,210,125),
('2024-01-01',2,'UltraSlim 13 Laptop','Electronics',620,280,140,85),
('2024-01-01',3,'SmartX Pro 5G','Electronics',1200,580,290,180),
('2024-01-01',4,'BudgetPhone Lite','Electronics',980,520,310,220),
('2024-01-01',5,'TabMax 10 Pro','Electronics',540,240,120,70),
('2024-04-01',1,'ProBook 15 Laptop','Electronics',920,460,240,142),
('2024-04-01',3,'SmartX Pro 5G','Electronics',1350,640,320,198),
('2024-04-01',9,'4K Monitor 27"','Electronics',480,210,105,68),
('2024-07-01',1,'ProBook 15 Laptop','Electronics',1050,520,270,160),
('2024-07-01',6,'Ergonomic Office Chair','Furniture',380,150,75,42),
('2024-07-01',7,'Standing Desk 140cm','Furniture',290,120,62,35),
('2024-07-01',12,'BI Suite Annual License','Software',220,95,48,32);
