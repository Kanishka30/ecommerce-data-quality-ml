-- DATA TYPES.
-- A value is "non-numeric" if it has a character other than digit . -  OR has no digit at all.
-- (staging columns are TEXT, so this is how we find 'abc', 'N/A', '--', '?' ...)

-- check: non_numeric_price | error | order_items
SELECT order_id || '|' || order_item_id AS row_key, 'price = ' || price AS detail
FROM {p}order_items
WHERE price IS NOT NULL AND TRIM(price) <> ''
  AND (price GLOB '*[^0-9.-]*' OR price NOT GLOB '*[0-9]*');

-- check: non_numeric_freight_value | error | order_items
SELECT order_id || '|' || order_item_id AS row_key, 'freight_value = ' || freight_value AS detail
FROM {p}order_items
WHERE freight_value IS NOT NULL AND TRIM(freight_value) <> ''
  AND (freight_value GLOB '*[^0-9.-]*' OR freight_value NOT GLOB '*[0-9]*');

-- check: non_numeric_payment_value | error | payments
SELECT order_id || '|' || payment_sequential AS row_key, 'payment_value = ' || payment_value AS detail
FROM {p}payments
WHERE payment_value IS NOT NULL AND TRIM(payment_value) <> ''
  AND (payment_value GLOB '*[^0-9.-]*' OR payment_value NOT GLOB '*[0-9]*');

-- check: invalid_purchase_timestamp | error | orders
SELECT DISTINCT order_id AS row_key, 'order_purchase_timestamp = ' || order_purchase_timestamp AS detail
FROM {p}orders
WHERE order_purchase_timestamp IS NOT NULL AND TRIM(order_purchase_timestamp) <> ''
  AND datetime(order_purchase_timestamp) IS NULL;

-- check: invalid_delivered_date | error | orders
SELECT DISTINCT order_id AS row_key, 'order_delivered_customer_date = ' || order_delivered_customer_date AS detail
FROM {p}orders
WHERE order_delivered_customer_date IS NOT NULL AND TRIM(order_delivered_customer_date) <> ''
  AND datetime(order_delivered_customer_date) IS NULL;
