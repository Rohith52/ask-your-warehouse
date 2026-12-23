import pytest

from ask_warehouse.guardrails import UnsafeSQL, ensure_limit, validate_sql


def test_allows_governed_select():
    sql = "SELECT category, SUM(line_total) AS value FROM fct_order_items GROUP BY 1 LIMIT 25"
    assert validate_sql(sql) == sql


@pytest.mark.parametrize("sql", [
    "DELETE FROM fct_order_items LIMIT 1",
    "UPDATE fct_order_items SET line_total = 0 LIMIT 1",
    "DROP TABLE fct_order_items",
    "SELECT * FROM raw_orders LIMIT 10",
    "SELECT * FROM fct_order_items; DROP TABLE fct_order_items",
    "SELECT * FROM fct_order_items",
    "SELECT * FROM fct_order_items LIMIT 100000",
    "SELECT * FROM fct_order_items UNION SELECT * FROM raw_orders LIMIT 10",
    "INSERT INTO fct_order_items VALUES (1) LIMIT 1",
])
def test_rejects_unsafe_sql(sql):
    with pytest.raises(UnsafeSQL):
        validate_sql(sql)


def test_ensure_limit():
    assert ensure_limit("SELECT 1 FROM fct_order_items").endswith("LIMIT 100")
    assert ensure_limit("SELECT 1 FROM fct_order_items LIMIT 5").endswith("LIMIT 5")


def test_extract_date_part_is_not_a_table_read():
    sql = (
        "SELECT SUM(line_total) AS value FROM fct_order_items "
        "WHERE EXTRACT(QUARTER FROM order_date) = ? LIMIT 1"
    )
    assert validate_sql(sql) == sql
