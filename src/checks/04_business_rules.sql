-- BUSINESS RULES

-- check: negative_price | error | order_items
SELECT order_id || '|' || order_item_id AS row_key, 'price = ' || price AS detail
FROM {p}order_items
WHERE price GLOB '-[0-9]*' AND price NOT GLOB '*[^0-9.-]*';

-- check: negative_freight_value | error | order_items
SELECT order_id || '|' || order_item_id AS row_key, 'freight_value = ' || freight_value AS detail
FROM {p}order_items
WHERE freight_value GLOB '-[0-9]*' AND freight_value NOT GLOB '*[^0-9.-]*';

-- check: delivery_before_purchase | error | orders
SELECT DISTINCT order_id AS row_key,
       'delivered ' || order_delivered_customer_date || ' < purchased ' || order_purchase_timestamp AS detail
FROM {p}orders
WHERE datetime(order_delivered_customer_date) < datetime(order_purchase_timestamp);

-- check: invalid_order_status | error | orders
SELECT DISTINCT order_id AS row_key, 'order_status = ' || COALESCE(order_status, 'NULL') AS detail
FROM {p}orders
WHERE order_status IS NULL
   OR order_status NOT IN ('delivered','shipped','canceled','unavailable',
                           'invoiced','processing','created','approved');

-- check: invalid_review_score | error | reviews
SELECT review_id || '|' || order_id AS row_key, 'review_score = ' || COALESCE(review_score, 'NULL') AS detail
FROM {p}reviews
WHERE review_score IS NULL OR CAST(review_score AS INTEGER) NOT BETWEEN 1 AND 5;

-- check: delivered_without_delivery_date | warning | orders
SELECT DISTINCT order_id AS row_key, 'status delivered but no delivery date' AS detail
FROM {p}orders
WHERE order_status = 'delivered'
  AND (order_delivered_customer_date IS NULL OR TRIM(order_delivered_customer_date) = '');

-- check: non_positive_payment_value | warning | payments
SELECT order_id || '|' || payment_sequential AS row_key, 'payment_value = ' || payment_value AS detail
FROM {p}payments
WHERE payment_value GLOB '*[0-9]*' AND payment_value NOT GLOB '*[^0-9.-]*'
  AND CAST(payment_value AS REAL) <= 0;
