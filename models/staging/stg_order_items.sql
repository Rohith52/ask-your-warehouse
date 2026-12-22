-- One row per item on an order.
CREATE OR REPLACE TABLE stg_order_items AS
SELECT
    order_item_id,
    order_id,
    product_id,
    quantity::INTEGER AS quantity,
    unit_price::DOUBLE AS unit_price,
    discount_rate::DOUBLE AS discount_rate,
    ROUND(quantity * unit_price * (1 - discount_rate), 2) AS line_total,
    is_returned::BOOLEAN AS is_returned
FROM raw_order_items;
