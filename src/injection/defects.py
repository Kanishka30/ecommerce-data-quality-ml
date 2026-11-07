"""One function per defect type. Each takes a DataFrame + rng, returns (df, list_of_affected_keys).

Start with 6: duplicate_orders, null_customer_id, orphan_customer_id,
negative_price, text_in_price, delivery_before_purchase.
Then add: payment_value<=0, review_score out of 1-5, missing product_category.
"""
