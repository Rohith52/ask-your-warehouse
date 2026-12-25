import pytest

from ask_warehouse.agent import ask
from ask_warehouse.planner import UnsupportedQuestion


def test_revenue_by_category_adds_up_to_total(warehouse):
    db_path, _counts = warehouse
    by_category = ask("Revenue by category", db_path)
    total = ask("What was total revenue?", db_path)
    assert len(by_category.rows) == 6
    assert sum(row[1] for row in by_category.rows) == pytest.approx(
        total.rows[0][0], rel=1e-9
    )
    assert by_category.source_tables == ["fct_order_items"]
    assert "LIMIT" in by_category.sql


def test_top_products_sorted(warehouse):
    db_path, _counts = warehouse
    answer = ask("Top 5 products by revenue", db_path)
    values = [row[1] for row in answer.rows]
    assert len(values) == 5
    assert values == sorted(values, reverse=True)


def test_monthly_trend_covers_two_years(warehouse):
    db_path, _counts = warehouse
    answer = ask("Monthly revenue trend", db_path)
    assert len(answer.rows) == 24


def test_compare_years(warehouse):
    db_path, _counts = warehouse
    answer = ask("Compare revenue in 2024 vs 2025", db_path)
    assert [row[0] for row in answer.rows] == [2024, 2025]
    assert "%" in answer.summary


def test_return_rate_is_a_share(warehouse):
    db_path, _counts = warehouse
    answer = ask("Return rate by category", db_path)
    assert all(0 < row[1] < 0.2 for row in answer.rows)


def test_unsupported_raises_with_examples(warehouse):
    db_path, _counts = warehouse
    with pytest.raises(UnsupportedQuestion) as error:
        ask("Which customers will churn?", db_path)
    assert "Revenue by category" in str(error.value)


def test_bottom_products_sorted_ascending(warehouse):
    db_path, _counts = warehouse
    answer = ask("Bottom 5 products by revenue", db_path)
    values = [row[1] for row in answer.rows]
    assert len(values) == 5
    assert values == sorted(values)
    assert "lowest" in answer.summary


def test_quarter_revenue_is_part_of_the_year(warehouse):
    db_path, _counts = warehouse
    q4 = ask("Revenue in Q4 2025", db_path)
    year = ask("Revenue in 2025", db_path)
    assert 0 < q4.rows[0][0] < year.rows[0][0]


def test_quarterly_trend_covers_two_years(warehouse):
    db_path, _counts = warehouse
    answer = ask("Quarterly revenue trend", db_path)
    assert [row[0] for row in answer.rows] == [
        "2024-Q1", "2024-Q2", "2024-Q3", "2024-Q4",
        "2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4",
    ]
    assert "Peak was 2025-Q4" in answer.summary
    # Quarters should add up to the same total as every other cut.
    total = ask("What was total revenue?", db_path)
    assert sum(row[1] for row in answer.rows) == pytest.approx(
        total.rows[0][0], rel=1e-9
    )
