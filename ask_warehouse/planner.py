"""Turn an English question into a governed SQL query.

This is deliberately not free-form text-to-SQL. The planner only
understands the metrics, dimensions, and filter values defined in
semantic/metrics.yml, and it builds SQL from those definitions.
That is the point of the project: every answer uses the same metric
definitions, and anything outside the semantic layer gets a clear
"here is what I can answer" instead of a made-up query.

The optional LLM planner in llm_planner.py has to produce the same
kind of plan (metric + dimension + filters) and pass the same
guardrails. It does not get to write raw SQL.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from .semantic import SemanticLayer

EXAMPLE_QUESTIONS = [
    "What was total revenue?",
    "Revenue by category",
    "Monthly revenue trend",
    "Top 5 products by revenue",
    "How many orders by channel in 2025?",
    "Average order value by region",
    "Return rate by category",
    "Revenue by category in the West",
    "Compare revenue in 2024 vs 2025",
    "Units sold by channel in December 2025",
    "Bottom 5 products by revenue",
    "Revenue by category in Q4 2025",
    "Quarterly revenue trend",
]

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
    "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
    "november": 11, "december": 12,
}


class UnsupportedQuestion(ValueError):
    def __init__(self, question):
        self.question = question
        super().__init__(
            "I cannot answer that with the metrics I have. "
            "Try one of these:\n- " + "\n- ".join(EXAMPLE_QUESTIONS)
        )


@dataclass
class Plan:
    metric: object
    dimension: object = None
    filters: list = field(default_factory=list)  # [(filter, value)]
    year: int = None
    month: tuple = None  # (year, month)
    month_number: int = None
    compare_years: tuple = None
    top_n: int = None
    bottom_n: int = None
    quarter: tuple = None  # (year, quarter 1-4)
    sql: str = ""
    params: list = field(default_factory=list)


def _find_metric(text, layer):
    candidates = []
    for metric in layer.metrics.values():
        for synonym in metric.synonyms:
            if re.search(rf"\b{re.escape(synonym)}\b", text):
                candidates.append((len(synonym), metric))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _find_dimension(text, layer, ranked_n):
    # Check quarter first: "quarterly revenue trend" also contains
    # "trend", but the person asked for quarters, not months.
    if re.search(r"\bquarterly\b|\b(?:by|per|each)\s+quarters?\b", text):
        return layer.dimensions["quarter"]
    # "monthly revenue", "revenue trend", "revenue over time"
    if re.search(r"\b(monthly|trend|over time)\b", text):
        return layer.dimensions["month"]
    for dimension in layer.dimensions.values():
        for synonym in dimension.synonyms:
            patterns = [
                rf"\b(?:by|per|each)\s+{re.escape(synonym)}\b",
                rf"\bwhich\s+{re.escape(synonym)}\b",
            ]
            if ranked_n:
                patterns.append(rf"\b(?:top|bottom)\s+\d+\s+{re.escape(synonym)}\b")
            if any(re.search(pattern, text) for pattern in patterns):
                return dimension
    return None


def _find_filters(text, layer):
    found = []
    for filter_def in layer.filters.values():
        for value in filter_def.values:
            if re.search(rf"\b{re.escape(value.lower())}\b", text):
                found.append((filter_def, value))
    return found


UNSUPPORTED_INTENT = re.compile(
    r"\b(forecast|predict|prediction|why|churn|will|future|next year|next month)\b"
)


def has_unsupported_intent(question: str) -> bool:
    """Future or cause questions are not warehouse lookups.

    This check runs before either planner, so an LLM cannot talk its
    way into answering a forecast or churn question either.
    """
    return bool(UNSUPPORTED_INTENT.search(" " + question.lower() + " "))


def plan_question(question: str, layer: SemanticLayer) -> Plan:
    text = " " + question.lower().strip().rstrip("?") + " "

    if has_unsupported_intent(question):
        raise UnsupportedQuestion(question)

    metric = _find_metric(text, layer)
    if metric is None:
        raise UnsupportedQuestion(question)

    top_match = re.search(r"\btop\s+(\d+)\b", text)
    top_n = int(top_match.group(1)) if top_match else None
    bottom_match = re.search(r"\bbottom\s+(\d+)\b", text)
    bottom_n = int(bottom_match.group(1)) if bottom_match else None
    ranked_n = top_n or bottom_n
    if ranked_n is not None and not (1 <= ranked_n <= 50):
        raise UnsupportedQuestion(question)
    if top_n and bottom_n:
        raise UnsupportedQuestion(question)

    dimension = _find_dimension(text, layer, ranked_n)
    if ranked_n and dimension is None:
        raise UnsupportedQuestion(question)

    filters = _find_filters(text, layer)

    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", text)]
    compare_years = None
    year = None
    month = None
    month_number = None

    quarter = None
    quarter_match = re.search(r"\bq([1-4])\s+(20\d{2})\b", text)
    if quarter_match:
        quarter = (int(quarter_match.group(2)), int(quarter_match.group(1)))
        years = [y for y in years if y != quarter[0]]

    month_match = re.search(
        r"\b(" + "|".join(MONTHS) + r")\s+(20\d{2})\b", text
    )
    if month_match:
        month = (int(month_match.group(2)), MONTHS[month_match.group(1)])
        years = [y for y in years if y != month[0]]
    else:
        month_only = re.search(r"\b(" + "|".join(MONTHS) + r")\b", text)
        # "may" is also a normal English word, so only treat it as a
        # month when a year follows it (handled above).
        if month_only and month_only.group(1) != "may":
            month_number = MONTHS[month_only.group(1)]

    distinct_years = sorted(set(years))
    if len(distinct_years) >= 2 and re.search(
        r"\b(compare|compared|vs|versus|change|changed|difference|from)\b", text
    ):
        compare_years = (distinct_years[0], distinct_years[1])
        dimension = None
    elif distinct_years:
        year = distinct_years[-1]

    plan = Plan(
        metric=metric,
        dimension=dimension,
        filters=filters,
        year=year,
        month=month,
        month_number=month_number,
        compare_years=compare_years,
        top_n=top_n,
        bottom_n=bottom_n,
        quarter=quarter,
    )
    plan.sql, plan.params = build_plan_sql(plan, layer)
    return plan


def build_plan_sql(plan: Plan, layer: SemanticLayer):
    where = []
    params = []
    for filter_def, value in plan.filters:
        where.append(f"{filter_def.column} = ?")
        params.append(value)
    if plan.month:
        where.append("order_month = ?")
        params.append(date(plan.month[0], plan.month[1], 1))
    elif plan.month_number:
        where.append("EXTRACT(MONTH FROM order_date) = ?")
        params.append(plan.month_number)
    if plan.quarter:
        where.append("order_year = ?")
        params.append(plan.quarter[0])
        where.append("EXTRACT(QUARTER FROM order_date) = ?")
        params.append(plan.quarter[1])
    if plan.year:
        where.append("order_year = ?")
        params.append(plan.year)

    metric_sql = f"{plan.metric.expression} AS value"
    table = layer.source_table

    if plan.compare_years:
        where.append("order_year IN (?, ?)")
        params.extend(plan.compare_years)
        sql = (
            f"SELECT order_year AS period, {metric_sql} FROM {table}"
            + (f" WHERE {' AND '.join(where)}" if where else "")
            + " GROUP BY 1 ORDER BY 1 LIMIT 10"
        )
        return sql, params

    if plan.dimension:
        column = plan.dimension.column
        if plan.dimension.name in ("month", "quarter"):
            order = "ORDER BY 1"
            limit = plan.top_n or 100
        else:
            order = "ORDER BY value ASC" if plan.bottom_n else "ORDER BY value DESC"
            limit = plan.top_n or plan.bottom_n or 25
        sql = (
            f"SELECT {column} AS label, {metric_sql} FROM {table}"
            + (f" WHERE {' AND '.join(where)}" if where else "")
            + f" GROUP BY 1 {order} LIMIT {limit}"
        )
        return sql, params

    sql = (
        f"SELECT {metric_sql} FROM {table}"
        + (f" WHERE {' AND '.join(where)}" if where else "")
        + " LIMIT 1"
    )
    return sql, params
