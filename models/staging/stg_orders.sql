-- One row per order, cleaned up from the raw extract.
CREATE OR REPLACE TABLE stg_orders AS
SELECT
    order_id,
    customer_id,
    CAST(order_date AS DATE) AS order_date,
    DATE_TRUNC('month', CAST(order_date AS DATE))::DATE AS order_month,
    EXTRACT(YEAR FROM CAST(order_date AS DATE))::INTEGER AS order_year,
    channel,
    region,
    state
FROM raw_orders;
