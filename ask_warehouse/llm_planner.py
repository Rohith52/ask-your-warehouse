"""Optional LLM planner, backed by a local Ollama model.

The model never writes SQL. It only picks from the governed
definitions in semantic/metrics.yml and answers with a small JSON
plan: metric, dimension, filters, ranking, period. That plan is
checked against the semantic layer allowlists, and only then does
the same SQL builder and guardrails from the rule-based planner run
it. Anything outside the allowlists is rejected, not guessed into a
query.

It is optional on purpose. With no Ollama running, the rule-based
planner still answers everything it answered before, with no API
key and no paid service. Turn the LLM planner on with:

    ASK_WAREHOUSE_LLM=ollama
    OLLAMA_MODEL=llama3.1            (optional, this is the default)
    OLLAMA_HOST=http://localhost:11434   (optional, this is the default)
"""

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from .planner import Plan, UnsupportedQuestion, build_plan_sql, has_unsupported_intent

DEFAULT_MODEL = "llama3.1"
DEFAULT_HOST = "http://localhost:11434"

# The only keys a plan may carry. A "sql" key, or anything else the
# model invents, gets the whole plan rejected.
PLAN_KEYS = {
    "unsupported", "metric", "dimension", "filters",
    "top_n", "bottom_n", "period",
}
PERIOD_KEYS = {"year", "month", "month_number", "quarter", "compare_years"}


class LLMPlannerError(RuntimeError):
    """The LLM planner could not produce a usable plan.

    Callers fall back to the rule-based planner on this error, so a
    missing Ollama or a bad model answer never breaks the app.
    """


@dataclass(frozen=True)
class LLMConfig:
    model: str = DEFAULT_MODEL
    host: str = DEFAULT_HOST

    @property
    def label(self):
        return f"llm (ollama:{self.model})"


def llm_config_from_env(env=None):
    """Return an LLMConfig if the LLM planner is switched on, else None."""
    env = os.environ if env is None else env
    if env.get("ASK_WAREHOUSE_LLM", "").strip().lower() != "ollama":
        return None
    return LLMConfig(
        model=env.get("OLLAMA_MODEL", "").strip() or DEFAULT_MODEL,
        host=(env.get("OLLAMA_HOST", "").strip() or DEFAULT_HOST).rstrip("/"),
    )


def default_llm_config(env=None):
    """Config for an explicit --planner llm run, env vars still honored."""
    env = os.environ if env is None else env
    return LLMConfig(
        model=env.get("OLLAMA_MODEL", "").strip() or DEFAULT_MODEL,
        host=(env.get("OLLAMA_HOST", "").strip() or DEFAULT_HOST).rstrip("/"),
    )


def build_prompt(question, layer):
    metrics = "\n".join(
        f'- "{m.name}": {m.label}. {m.description}'
        for m in layer.metrics.values()
    )
    dimensions = "\n".join(
        f'- "{d.name}": {d.label}. {d.description}'
        for d in layer.dimensions.values()
    )
    filters = "\n".join(
        f'- "{f.name}": one of {list(f.values)}'
        for f in layer.filters.values()
    )
    return f"""You turn a business question into a JSON plan for a governed warehouse.
You do not write SQL. You only pick from the definitions below.

Metrics (pick exactly one name):
{metrics}

Dimensions (pick one name, or null for a single total):
{dimensions}

Filters (optional, only these names and values):
{filters}

Reply with JSON only, in exactly this shape:
{{"metric": "revenue", "dimension": "category", "filters": {{"region": "West"}}, "top_n": null, "bottom_n": null, "period": {{"year": null, "month": null, "month_number": null, "quarter": null, "compare_years": null}}}}

Rules:
- "top_n" or "bottom_n" is an integer from 1 to 50 for rankings, else null. Rankings need a dimension.
- "period.year" is a year like 2025, else null.
- "period.month" is "YYYY-MM" like "2025-12", else null.
- "period.month_number" is 1 to 12 when a month is named with no year, else null.
- "period.quarter" is {{"year": 2025, "quarter": 4}}, else null.
- "period.compare_years" is [2024, 2025] for a two-year comparison, else null. Comparisons have no dimension.
- Use null for anything the question does not ask for.
- If the question cannot be answered with these metrics and dimensions, reply {{"unsupported": true}}.
- Never add keys. Never write SQL.

Question: {question}
JSON:"""


def _call_ollama(prompt, config, timeout=60):
    """POST to Ollama's generate API and return the model's text.

    Standard library only, so the LLM planner adds no new dependency.
    """
    payload = json.dumps({
        "model": config.model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0},
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{config.host}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise LLMPlannerError(
            f"Could not reach Ollama at {config.host} ({error})."
        ) from error
    text = body.get("response")
    if not isinstance(text, str) or not text.strip():
        raise LLMPlannerError("Ollama returned an empty answer.")
    return text


def parse_plan_json(text):
    """Parse the model's answer into a dict, or raise LLMPlannerError."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
    except ValueError as error:
        raise LLMPlannerError(
            "The model did not return valid JSON, so its plan was rejected."
        ) from error
    if not isinstance(data, dict):
        raise LLMPlannerError("The model plan was not a JSON object.")
    return data


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _canonical(value, options, what):
    """Match a model-picked name to the allowlist, or reject it."""
    if not isinstance(value, str):
        raise LLMPlannerError(f"Plan {what} was not a name: {value!r}.")
    for option in options:
        if option.lower() == value.strip().lower():
            return option
    raise LLMPlannerError(
        f"Plan {what} {value!r} is not in the semantic layer, so it was rejected."
    )


def plan_from_llm_dict(data, question, layer):
    """Validate a model plan against the semantic layer and build SQL.

    Every name and value must already exist in semantic/metrics.yml.
    Unknown metrics, dimensions, filters, or values are rejected.
    Nothing from the model reaches SQL except through the existing
    governed builder, with values passed as parameters.
    """
    unknown = set(data) - PLAN_KEYS
    if unknown:
        raise LLMPlannerError(
            f"Plan had keys outside the governed shape: {sorted(unknown)}."
        )
    if data.get("unsupported") is True:
        raise UnsupportedQuestion(question)

    metric_name = _canonical(data.get("metric"), layer.metrics, "metric")
    metric = layer.metrics[metric_name]

    dimension = None
    if data.get("dimension") is not None:
        dimension_name = _canonical(
            data["dimension"], layer.dimensions, "dimension"
        )
        dimension = layer.dimensions[dimension_name]

    filters = []
    raw_filters = data.get("filters") or {}
    if not isinstance(raw_filters, dict):
        raise LLMPlannerError("Plan filters were not an object.")
    for name, value in raw_filters.items():
        filter_name = _canonical(name, layer.filters, "filter")
        filter_def = layer.filters[filter_name]
        values = value if isinstance(value, list) else [value]
        for item in values:
            canonical = _canonical(item, filter_def.values, "filter value")
            filters.append((filter_def, canonical))

    top_n = data.get("top_n")
    bottom_n = data.get("bottom_n")
    for label, ranked in (("top_n", top_n), ("bottom_n", bottom_n)):
        if ranked is not None and not (_is_int(ranked) and 1 <= ranked <= 50):
            raise LLMPlannerError(f"Plan {label} was not 1 to 50: {ranked!r}.")
    if top_n and bottom_n:
        raise LLMPlannerError("Plan asked for both top and bottom rankings.")
    if (top_n or bottom_n) and dimension is None:
        raise LLMPlannerError("Plan ranking had no dimension.")

    period = data.get("period") or {}
    if not isinstance(period, dict):
        raise LLMPlannerError("Plan period was not an object.")
    unknown_period = set(period) - PERIOD_KEYS
    if unknown_period:
        raise LLMPlannerError(
            f"Plan period had unknown keys: {sorted(unknown_period)}."
        )

    year = period.get("year")
    if year is not None and not (_is_int(year) and 2000 <= year <= 2099):
        raise LLMPlannerError(f"Plan year was not a year: {year!r}.")

    month = None
    raw_month = period.get("month")
    if raw_month is not None:
        match = re.fullmatch(r"(20\d{2})-(0[1-9]|1[0-2])", str(raw_month))
        if not match:
            raise LLMPlannerError(f"Plan month was not YYYY-MM: {raw_month!r}.")
        month = (int(match.group(1)), int(match.group(2)))

    month_number = period.get("month_number")
    if month_number is not None and not (
        _is_int(month_number) and 1 <= month_number <= 12
    ):
        raise LLMPlannerError(f"Plan month_number was not 1 to 12: {month_number!r}.")

    quarter = None
    raw_quarter = period.get("quarter")
    if raw_quarter is not None:
        if isinstance(raw_quarter, dict):
            q_year, q_num = raw_quarter.get("year"), raw_quarter.get("quarter")
        else:
            match = re.fullmatch(r"(20\d{2})-?[Qq]([1-4])", str(raw_quarter))
            q_year = int(match.group(1)) if match else None
            q_num = int(match.group(2)) if match else None
        if not (_is_int(q_year) and 2000 <= q_year <= 2099
                and _is_int(q_num) and 1 <= q_num <= 4):
            raise LLMPlannerError(f"Plan quarter was not valid: {raw_quarter!r}.")
        quarter = (q_year, q_num)

    compare_years = None
    raw_compare = period.get("compare_years")
    if raw_compare is not None:
        if not (
            isinstance(raw_compare, list)
            and len(raw_compare) == 2
            and all(_is_int(y) and 2000 <= y <= 2099 for y in raw_compare)
            and raw_compare[0] != raw_compare[1]
        ):
            raise LLMPlannerError(
                f"Plan compare_years was not two years: {raw_compare!r}."
            )
        compare_years = tuple(sorted(raw_compare))
        dimension = None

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


def plan_question_llm(question, layer, config=None, transport=None):
    """Ask the local model for a plan, validate it, build governed SQL.

    transport is a callable(prompt, config) -> model text. Tests pass
    a fake one, so no Ollama needs to be running to test this path.
    """
    if has_unsupported_intent(question):
        raise UnsupportedQuestion(question)
    config = config or default_llm_config()
    prompt = build_prompt(question, layer)
    if transport is not None:
        try:
            text = transport(prompt, config)
        except LLMPlannerError:
            raise
        except Exception as error:
            raise LLMPlannerError(f"LLM planner failed ({error}).") from error
    else:
        text = _call_ollama(prompt, config)
    return plan_from_llm_dict(parse_plan_json(text), question, layer)
