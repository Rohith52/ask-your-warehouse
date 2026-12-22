CREATE OR REPLACE TABLE dim_products AS
SELECT product_id, product_name, category, base_price
FROM raw_products;
