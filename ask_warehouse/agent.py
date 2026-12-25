"""Ask a question, get an answer with the SQL and sources attached."""

from dataclasses import dataclass
from pathlib import Path

import duckdb

from .build import build_warehouse
from .guardrails import validate_sql
from .llm_planner import (
    LLMPlannerError,
    default_llm_config,
    llm_config_from_env,
    plan_question_llm,
)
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
    planner: str = "rules"
    planner_note: str = None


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
        if plan.dimension.name == "quarter":
            peak = max(rows, key=lambda row: row[1])
            return (
                f"{metric.label} by quarter, {len(rows)} quarters. "
                f"Peak was {peak[0]} at {format_value(peak[1], metric.format)}."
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


def _plan(question, layer, planner, llm_transport):
    """Pick a planner. Returns (plan, planner_label, note).

    auto uses the LLM planner only when ASK_WAREHOUSE_LLM=ollama is
    set, otherwise the rule-based planner. llm tries Ollama either
    way. If the LLM is unreachable or its plan fails validation, we
    fall back to the rule-based planner and say so in the note,
    instead of failing the question.
    """
    if planner not in ("auto", "rules", "llm"):
        raise ValueError(f"Unknown planner: {planner!r}. Use auto, rules, or llm.")
    config = None
    if planner == "llm":
        config = default_llm_config()
    elif planner == "auto":
        config = llm_config_from_env()
    if config is None:
        return plan_question(question, layer), "rules", None
    try:
        plan = plan_question_llm(
            question, layer, config=config, transport=llm_transport
        )
    except UnsupportedQuestion:
        if planner == "llm":
            raise
        # In auto mode, give the rule-based planner a chance before
        # refusing. Forecast and churn questions are refused by both.
        return (
            plan_question(question, layer),
            "rules",
            "The LLM planner could not plan that, so the rule-based planner answered.",
        )
    except LLMPlannerError as error:
        return (
            plan_question(question, layer),
            "rules",
            f"LLM planner unavailable ({error}) Rule-based planner answered instead.",
        )
    return plan, config.label, None


def ask(question: str, db_path: Path = DEFAULT_DB, planner: str = "auto",
        llm_transport=None) -> Answer:
    db_path = Path(db_path)
    if not db_path.exists():
        build_warehouse(db_path)
    layer = load_semantic()
    plan, planner_label, planner_note = _plan(
        question, layer, planner, llm_transport
    )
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
        planner=planner_label,
        planner_note=planner_note,
    )
