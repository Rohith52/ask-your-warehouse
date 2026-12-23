"""Ask a question, get an answer with the SQL and sources attached."""

from dataclasses import dataclass
from pathlib import Path

import duckdb

from .build import build_warehouse
from .guardrails import validate_sql
from .paths import DEFAULT_DB
from .planner import UnsupportedQuestion, plan_question
from .semantic import load_semantic

__all__ = ["Answer", "UnsupportedQuestion", "ask", "format_value"]


@dataclass
class Answer:
    question: str
    summary: str
    columns: list
    rows: list
    sql: str
    source_tables: list
    metric_label: str
    metric_description: str
    metric_format: str = "integer"
    dimension_label: str = None


def format_value(value, fmt):
    if value is None:
        return "n/a"
    if fmt == "currency":
        return f"${value:,.2f}" if abs(value) < 1000 else f"${value:,.0f}"
    if fmt == "percent":
        return f"{value * 100:.1f}%"
    return f"{int(round(value)):,}"


def _summarize(plan, rows):
    metric = plan.metric
    if plan.compare_years and len(rows) == 2:
        (year_a, value_a), (year_b, value_b) = rows
        if value_a:
            change = (value_b - value_a) / abs(value_a) * 100
            direction = "up" if change >= 0 else "down"
            return (
                f"{metric.label} was {format_value(value_a, metric.format)} in "
                f"{year_a} and {format_value(value_b, metric.format)} in {year_b}, "
                f"{direction} {abs(change):.1f}%."
            )
    if plan.dimension and rows:
        if plan.dimension.name == "month":
            peak = max(rows, key=lambda row: row[1])
            peak_label = peak[0].strftime("%B %Y")
            return (
                f"{metric.label} by month, {len(rows)} months. "
                f"Peak was {peak_label} at {format_value(peak[1], metric.format)}."
            )
        top = rows[0]
        if plan.bottom_n:
            summary = (
                f"{top[0]} had the lowest {metric.label.lower()} at "
                f"{format_value(top[1], metric.format)}"
            )
        else:
            summary = (
                f"{top[0]} led {metric.label.lower()} at "
                f"{format_value(top[1], metric.format)}"
            )
        if len(rows) > 1:
            summary += (
                f", followed by {rows[1][0]} at "
                f"{format_value(rows[1][1], metric.format)}"
            )
        return summary + "."
    if rows:
        return f"{metric.label}: {format_value(rows[0][0], metric.format)}."
    return "No rows matched that question."


def ask(question: str, db_path: Path = DEFAULT_DB) -> Answer:
    db_path = Path(db_path)
    if not db_path.exists():
        build_warehouse(db_path)
    layer = load_semantic()
    plan = plan_question(question, layer)
    sql = validate_sql(plan.sql)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        cursor = con.execute(sql, plan.params)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
    finally:
        con.close()
    # Show the SQL with values filled in so a person can copy it into
    # DuckDB and check the answer. Execution above stayed parameterized.
    display_sql = sql
    for param in plan.params:
        rendered = f"'{param}'" if isinstance(param, str) else str(param)
        if hasattr(param, "isoformat") and not isinstance(param, str):
            rendered = f"DATE '{param.isoformat()}'"
        display_sql = display_sql.replace("?", rendered, 1)
    return Answer(
        question=question,
        summary=_summarize(plan, rows),
        columns=columns,
        rows=rows,
        sql=display_sql,
        source_tables=[layer.source_table],
        metric_label=plan.metric.label,
        metric_description=plan.metric.description,
        metric_format=plan.metric.format,
        dimension_label=plan.dimension.label if plan.dimension else None,
    )
