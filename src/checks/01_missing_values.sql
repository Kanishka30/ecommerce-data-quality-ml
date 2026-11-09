-- MISSING VALUES.  Format of every check:
--   -- check: <name> | <error|warning> | <table>
--   a query returning exactly 2 columns: row_key, detail
-- {p} is replaced by the table prefix: stg_ (staging) or tgt_ (target).
-- error   = row is rejected (quarantined) by the ETL.
-- warning = reported, but the row is kept.

-- check: missing_order_id | error | orders
SELECT 'rowid:' || rowid AS row_key, 'order_id is empty' AS detail
FROM {p}orders
WHERE order_id IS NULL OR TRIM(order_id) = '';

-- check: missing_customer_id | error | orders
SELECT DISTINCT order_id AS row_key, 'customer_id is empty' AS detail
FROM {p}orders
WHERE customer_id IS NULL OR TRIM(customer_id) = '';

-- check: missing_product_id | error | order_items
SELECT order_id || '|' || order_item_id AS row_key, 'product_id is empty' AS detail
FROM {p}order_items
WHERE product_id IS NULL OR TRIM(product_id) = '';

-- check: missing_seller_id | error | order_items
SELECT order_id || '|' || order_item_id AS row_key, 'seller_id is empty' AS detail
FROM {p}order_items
WHERE seller_id IS NULL OR TRIM(seller_id) = '';

-- check: missing_price | error | order_items
SELECT order_id || '|' || order_item_id AS row_key, 'price is empty' AS detail
FROM {p}order_items
WHERE price IS NULL OR TRIM(price) = '';

-- check: missing_product_category | warning | products
SELECT product_id AS row_key, 'product_category_name is empty' AS detail
FROM {p}products
WHERE product_category_name IS NULL OR TRIM(product_category_name) = '';
