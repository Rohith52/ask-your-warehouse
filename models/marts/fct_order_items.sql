-- Mart table the semantic layer reads.
-- Grain: one row per order item, with the order and product details
-- denormalized onto it so questions stay simple and fast.
CREATE OR REPLACE TABLE fct_order_items AS
SELECT
    i.order_item_id,
    i.order_id,
    o.customer_id,
    o.order_date,
    o.order_month,
    o.order_year,
    o.channel,
    o.region,
    o.state,
    p.product_id,
    p.product_name,
    p.category,
    i.quantity,
    i.unit_price,
    i.discount_rate,
    i.line_total,
    i.is_returned
FROM stg_order_items i
JOIN stg_orders o ON o.order_id = i.order_id
JOIN raw_products p ON p.product_id = i.product_id;
