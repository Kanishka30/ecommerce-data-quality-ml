-- DUPLICATES

-- check: duplicate_order_id | error | orders
SELECT order_id AS row_key, 'appears ' || COUNT(*) || ' times' AS detail
FROM {p}orders
WHERE order_id IS NOT NULL
GROUP BY order_id
HAVING COUNT(*) > 1;

-- check: duplicate_customer_id | error | customers
SELECT customer_id AS row_key, 'appears ' || COUNT(*) || ' times' AS detail
FROM {p}customers
WHERE customer_id IS NOT NULL
GROUP BY customer_id
HAVING COUNT(*) > 1;

-- check: duplicate_order_item | error | order_items
SELECT order_id || '|' || order_item_id AS row_key, 'appears ' || COUNT(*) || ' times' AS detail
FROM {p}order_items
GROUP BY order_id, order_item_id
HAVING COUNT(*) > 1;

-- check: duplicate_review_id | warning | reviews
SELECT review_id AS row_key, 'appears ' || COUNT(*) || ' times' AS detail
FROM {p}reviews
WHERE review_id IS NOT NULL
GROUP BY review_id
HAVING COUNT(*) > 1;
