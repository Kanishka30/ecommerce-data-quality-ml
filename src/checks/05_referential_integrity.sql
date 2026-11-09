-- REFERENTIAL INTEGRITY (child key must exist in parent table)

-- check: orders_orphan_customer | error | orders
SELECT DISTINCT o.order_id AS row_key, 'customer_id ' || o.customer_id || ' not in customers' AS detail
FROM {p}orders o
WHERE o.customer_id IS NOT NULL AND TRIM(o.customer_id) <> ''
  AND NOT EXISTS (SELECT 1 FROM {p}customers c WHERE c.customer_id = o.customer_id);

-- check: items_orphan_order | error | order_items
SELECT i.order_id || '|' || i.order_item_id AS row_key, 'order_id not in orders' AS detail
FROM {p}order_items i
WHERE NOT EXISTS (SELECT 1 FROM {p}orders o WHERE o.order_id = i.order_id);

-- check: items_orphan_product | error | order_items
SELECT i.order_id || '|' || i.order_item_id AS row_key, 'product_id ' || i.product_id || ' not in products' AS detail
FROM {p}order_items i
WHERE i.product_id IS NOT NULL AND TRIM(i.product_id) <> ''
  AND NOT EXISTS (SELECT 1 FROM {p}products p WHERE p.product_id = i.product_id);

-- check: items_orphan_seller | error | order_items
SELECT i.order_id || '|' || i.order_item_id AS row_key, 'seller_id ' || i.seller_id || ' not in sellers' AS detail
FROM {p}order_items i
WHERE i.seller_id IS NOT NULL AND TRIM(i.seller_id) <> ''
  AND NOT EXISTS (SELECT 1 FROM {p}sellers s WHERE s.seller_id = i.seller_id);

-- check: payments_orphan_order | error | payments
SELECT p.order_id || '|' || p.payment_sequential AS row_key, 'order_id not in orders' AS detail
FROM {p}payments p
WHERE NOT EXISTS (SELECT 1 FROM {p}orders o WHERE o.order_id = p.order_id);

-- check: reviews_orphan_order | error | reviews
SELECT r.review_id || '|' || r.order_id AS row_key, 'order_id not in orders' AS detail
FROM {p}reviews r
WHERE NOT EXISTS (SELECT 1 FROM {p}orders o WHERE o.order_id = r.order_id);

-- check: orders_without_items | warning | orders
SELECT DISTINCT o.order_id AS row_key, 'order has no order_items' AS detail
FROM {p}orders o
WHERE NOT EXISTS (SELECT 1 FROM {p}order_items i WHERE i.order_id = o.order_id);

-- check: category_not_in_translation | warning | products
SELECT p.product_id AS row_key, 'category ' || p.product_category_name || ' has no English translation' AS detail
FROM {p}products p
WHERE p.product_category_name IS NOT NULL AND TRIM(p.product_category_name) <> ''
  AND NOT EXISTS (SELECT 1 FROM {p}translation t WHERE t.product_category_name = p.product_category_name);
