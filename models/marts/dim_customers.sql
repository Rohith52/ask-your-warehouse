CREATE OR REPLACE TABLE dim_customers AS
SELECT customer_id, region, state, signup_date
FROM raw_customers;
