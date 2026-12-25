import pytest

from ask_warehouse.planner import UnsupportedQuestion, plan_question
from ask_warehouse.semantic import load_semantic

LAYER = load_semantic()


def test_total_metric():
    plan = plan_question("What was total revenue?", LAYER)
    assert plan.metric.name == "revenue"
    assert plan.dimension is None
    assert "fct_order_items" in plan.sql


def test_metric_by_dimension():
    plan = plan_question("Revenue by category", LAYER)
    assert plan.dimension.name == "category"
    assert "GROUP BY 1" in plan.sql


def test_monthly_trend():
    plan = plan_question("Monthly revenue trend", LAYER)
    assert plan.dimension.name == "month"
    assert "ORDER BY 1" in plan.sql


def test_top_n():
    plan = plan_question("Top 5 products by revenue", LAYER)
    assert plan.top_n == 5
    assert plan.dimension.name == "product"
    assert plan.sql.endswith("LIMIT 5")


def test_filter_and_year():
    plan = plan_question("How many orders by channel in 2025?", LAYER)
    assert plan.metric.name == "orders"
    assert plan.dimension.name == "channel"
    assert plan.year == 2025
    assert 2025 in plan.params


def test_region_filter():
    plan = plan_question("Revenue by category in the West", LAYER)
    assert [(f.name, v) for f, v in plan.filters] == [("region", "West")]


def test_month_filter():
    plan = plan_question("Units sold by channel in December 2025", LAYER)
    assert plan.metric.name == "units_sold"
    assert plan.month == (2025, 12)


def test_compare_years():
    plan = plan_question("Compare revenue in 2024 vs 2025", LAYER)
    assert plan.compare_years == (2024, 2025)


def test_unsupported_question():
    with pytest.raises(UnsupportedQuestion):
        plan_question("Why did customers churn last quarter?", LAYER)
    with pytest.raises(UnsupportedQuestion):
        plan_question("Forecast revenue for next year", LAYER)


def test_bottom_n():
    plan = plan_question("Bottom 5 products by revenue", LAYER)
    assert plan.bottom_n == 5
    assert plan.dimension.name == "product"
    assert "ORDER BY value ASC" in plan.sql
    assert plan.sql.endswith("LIMIT 5")


def test_quarter_filter():
    plan = plan_question("Revenue by category in Q4 2025", LAYER)
    assert plan.quarter == (2025, 4)
    assert plan.year is None
    assert plan.params == [2025, 4]


def test_top_and_bottom_together_unsupported():
    with pytest.raises(UnsupportedQuestion):
        plan_question("Top 5 and bottom 5 products by revenue", LAYER)


def test_quarterly_trend():
    plan = plan_question("Quarterly revenue trend", LAYER)
    assert plan.dimension.name == "quarter"
    assert plan.quarter is None
    assert "ORDER BY 1" in plan.sql


def test_revenue_by_quarter_in_year():
    plan = plan_question("Revenue by quarter in 2025", LAYER)
    assert plan.dimension.name == "quarter"
    assert plan.year == 2025
