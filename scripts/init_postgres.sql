-- ============================================================
--  PostgreSQL · sales_db  (Operational / Transactional data)
-- ============================================================

-- Customers
CREATE TABLE IF NOT EXISTS customers (
    customer_id   SERIAL PRIMARY KEY,
    first_name    VARCHAR(50)  NOT NULL,
    last_name     VARCHAR(50)  NOT NULL,
    email         VARCHAR(100) UNIQUE NOT NULL,
    country       VARCHAR(50)  NOT NULL,
    city          VARCHAR(50),
    segment       VARCHAR(20)  CHECK (segment IN ('Consumer','Corporate','SMB')),
    created_at    TIMESTAMP    DEFAULT NOW()
);

-- Products
CREATE TABLE IF NOT EXISTS products (
    product_id    SERIAL PRIMARY KEY,
    sku           VARCHAR(30)  UNIQUE NOT NULL,
    name          VARCHAR(100) NOT NULL,
    category      VARCHAR(50)  NOT NULL,
    subcategory   VARCHAR(50),
    unit_price    NUMERIC(10,2) NOT NULL,
    cost_price    NUMERIC(10,2) NOT NULL,
    stock_qty     INT          DEFAULT 0
);

-- Orders
CREATE TABLE IF NOT EXISTS orders (
    order_id      SERIAL PRIMARY KEY,
    customer_id   INT REFERENCES customers(customer_id),
    order_date    DATE         NOT NULL,
    status        VARCHAR(20)  CHECK (status IN ('pending','processing','shipped','delivered','cancelled')),
    total_amount  NUMERIC(12,2),
    shipping_country VARCHAR(50)
);

-- Order lines
CREATE TABLE IF NOT EXISTS order_items (
    item_id       SERIAL PRIMARY KEY,
    order_id      INT REFERENCES orders(order_id),
    product_id    INT REFERENCES products(product_id),
    quantity      INT          NOT NULL,
    unit_price    NUMERIC(10,2) NOT NULL,
    discount_pct  NUMERIC(5,2) DEFAULT 0
);

-- Sales reps
CREATE TABLE IF NOT EXISTS sales_reps (
    rep_id        SERIAL PRIMARY KEY,
    name          VARCHAR(100) NOT NULL,
    region        VARCHAR(50)  NOT NULL,
    hire_date     DATE         NOT NULL,
    quota_usd     NUMERIC(12,2)
);

-- Rep → Order mapping
CREATE TABLE IF NOT EXISTS order_reps (
    order_id INT REFERENCES orders(order_id),
    rep_id   INT REFERENCES sales_reps(rep_id),
    PRIMARY KEY (order_id, rep_id)
);

-- ── Dummy Data ─────────────────────────────

INSERT INTO customers (first_name, last_name, email, country, city, segment) VALUES
('Alice','Martínez','alice@example.com','Spain','Madrid','Consumer'),
('Bob','Schmidt','bob@example.com','Germany','Berlin','Corporate'),
('Carla','Dupont','carla@example.com','France','Paris','SMB'),
('David','Johnson','david@example.com','USA','New York','Corporate'),
('Eva','Rossi','eva@example.com','Italy','Milan','Consumer'),
('Frank','Tanaka','frank@example.com','Japan','Tokyo','Corporate'),
('Grace','Lee','grace@example.com','South Korea','Seoul','SMB'),
('Hugo','Silva','hugo@example.com','Brazil','São Paulo','Consumer'),
('Iris','Müller','iris@example.com','Germany','Munich','Corporate'),
('Jack','Brown','jack@example.com','USA','Chicago','Consumer'),
('Keiko','Yamamoto','keiko@example.com','Japan','Osaka','SMB'),
('Lena','Novak','lena@example.com','Czech Republic','Prague','Consumer');

INSERT INTO products (sku, name, category, subcategory, unit_price, cost_price, stock_qty) VALUES
('LAPTOP-001','ProBook 15 Laptop','Electronics','Computers',1299.99,750.00,120),
('LAPTOP-002','UltraSlim 13 Laptop','Electronics','Computers',999.99,580.00,85),
('PHONE-001','SmartX Pro 5G','Electronics','Phones',799.99,420.00,200),
('PHONE-002','BudgetPhone Lite','Electronics','Phones',299.99,140.00,350),
('TABLET-001','TabMax 10 Pro','Electronics','Tablets',549.99,300.00,75),
('CHAIR-001','Ergonomic Office Chair','Furniture','Seating',449.99,180.00,40),
('DESK-001','Standing Desk 140cm','Furniture','Desks',699.99,300.00,30),
('HEADSET-001','NoiseClear Pro Headset','Accessories','Audio',199.99,80.00,160),
('MONITOR-001','4K Monitor 27"','Electronics','Displays',599.99,320.00,90),
('KEYBOARD-001','MechKey TKL','Accessories','Input',129.99,55.00,220),
('MOUSE-001','Wireless Precision Mouse','Accessories','Input',59.99,22.00,300),
('SOFTWARE-001','BI Suite Annual License','Software','Analytics',1199.99,0.00,9999);

INSERT INTO sales_reps (name, region, hire_date, quota_usd) VALUES
('Carlos Vega','EMEA','2020-03-01',500000),
('Sarah Kim','APAC','2019-07-15',400000),
('Tom Walker','AMER','2021-01-10',600000),
('Anna Fischer','EMEA','2018-05-20',550000);

INSERT INTO orders (customer_id, order_date, status, total_amount, shipping_country) VALUES
(1,'2024-01-05','delivered',2599.98,'Spain'),
(2,'2024-01-12','delivered',1299.99,'Germany'),
(3,'2024-01-18','delivered',849.98,'France'),
(4,'2024-02-02','delivered',3599.97,'USA'),
(5,'2024-02-14','delivered',799.99,'Italy'),
(6,'2024-02-20','shipped',1849.98,'Japan'),
(7,'2024-03-01','delivered',729.98,'South Korea'),
(8,'2024-03-15','processing',1299.99,'Brazil'),
(9,'2024-03-22','delivered',2199.98,'Germany'),
(10,'2024-04-05','delivered',659.98,'USA'),
(1,'2024-04-18','delivered',1199.99,'Spain'),
(2,'2024-05-02','delivered',449.99,'Germany'),
(11,'2024-05-10','cancelled',299.99,'Japan'),
(12,'2024-05-25','delivered',599.99,'Czech Republic'),
(4,'2024-06-03','delivered',4799.96,'USA'),
(3,'2024-06-18','pending',1199.99,'France'),
(6,'2024-07-01','delivered',1299.99,'Japan'),
(7,'2024-07-14','delivered',2599.98,'South Korea'),
(5,'2024-08-02','shipped',549.99,'Italy'),
(8,'2024-08-20','delivered',199.99,'Brazil');

INSERT INTO order_items (order_id, product_id, quantity, unit_price, discount_pct) VALUES
(1,1,2,1299.99,0.00),(1,10,1,129.99,5.00),
(2,1,1,1299.99,0.00),
(3,3,1,799.99,5.00),(3,11,1,59.99,0.00),
(4,1,1,1299.99,10.00),(4,9,1,599.99,0.00),(4,8,1,199.99,0.00),(4,12,1,1199.99,0.00),
(5,3,1,799.99,0.00),
(6,5,1,549.99,0.00),(6,9,1,599.99,5.00),(6,8,1,199.99,0.00),(6,10,1,129.99,0.00),
(7,4,2,299.99,5.00),(7,11,1,59.99,0.00),(7,10,1,129.99,0.00),
(8,1,1,1299.99,0.00),
(9,9,1,599.99,0.00),(9,7,1,699.99,0.00),(9,8,1,199.99,0.00),(9,10,1,129.99,0.00),
(10,3,1,799.99,10.00),(10,11,1,59.99,0.00),(10,10,1,129.99,0.00),
(11,12,1,1199.99,0.00),
(12,6,1,449.99,0.00),
(13,4,1,299.99,0.00),
(14,9,1,599.99,0.00),
(15,1,2,1299.99,15.00),(15,2,1,999.99,0.00),(15,12,1,1199.99,5.00),
(16,12,1,1199.99,0.00),
(17,2,1,999.99,0.00),(17,8,1,199.99,0.00),(17,10,1,129.99,0.00),
(18,1,2,1299.99,0.00),
(19,5,1,549.99,0.00),
(20,8,1,199.99,0.00);

INSERT INTO order_reps (order_id, rep_id) VALUES
(1,1),(2,1),(3,1),(4,3),(5,1),(6,2),(7,2),
(8,3),(9,1),(10,3),(11,1),(12,1),(13,2),
(14,1),(15,3),(16,1),(17,2),(18,2),(19,1),(20,3);

-- ── Views for convenience ──────────────────
CREATE OR REPLACE VIEW v_order_summary AS
SELECT
    o.order_id,
    o.order_date,
    o.status,
    c.first_name || ' ' || c.last_name AS customer_name,
    c.country AS customer_country,
    c.segment,
    sr.name AS rep_name,
    sr.region,
    o.total_amount
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
LEFT JOIN order_reps ore ON ore.order_id = o.order_id
LEFT JOIN sales_reps sr ON sr.rep_id = ore.rep_id;

CREATE OR REPLACE VIEW v_product_sales AS
SELECT
    p.product_id,
    p.sku,
    p.name AS product_name,
    p.category,
    p.subcategory,
    SUM(oi.quantity) AS total_units_sold,
    SUM(oi.quantity * oi.unit_price * (1 - oi.discount_pct/100)) AS total_revenue,
    SUM(oi.quantity * (oi.unit_price - p.cost_price)) AS total_margin
FROM products p
JOIN order_items oi ON oi.product_id = p.product_id
JOIN orders o ON o.order_id = oi.order_id
WHERE o.status != 'cancelled'
GROUP BY p.product_id, p.sku, p.name, p.category, p.subcategory;
