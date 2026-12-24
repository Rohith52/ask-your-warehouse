"""LLM planner tests. The model call is faked, so no Ollama is needed.

The point of these tests is the boundary: a good plan gets through,
anything outside the semantic layer gets rejected or falls back to
the rule-based planner, and forecast or churn questions are refused
before the model is even asked.
"""

import json
import urllib.error

import pytest

from ask_warehouse.agent import ask
from ask_warehouse.llm_planner import (
    LLMPlannerError,
    llm_config_from_env,
    parse_plan_json,
    plan_from_llm_dict,
    plan_question_llm,
)
from ask_warehouse.planner import UnsupportedQuestion
from ask_warehouse.semantic import load_semantic


def fake_transport(payload):
    """Return a transport that answers with the given plan or text."""
    def transport(prompt, config):
        assert "You do not write SQL" in prompt
        return payload if isinstance(payload, str) else json.dumps(payload)
    return transport


REVENUE_BY_CATEGORY = {
    "metric": "revenue",
    "dimension": "category",
    "filters": {},
    "top_n": None,
    "bottom_n": None,
    "period": {"year": None, "month": None, "month_number": None,
               "quarter": None, "compare_years": None},
}


def test_valid_llm_plan_answers_end_to_end(warehouse):
    db_path, _counts = warehouse
    answer = ask(
        "Which categories made the most money?",
        db_path,
        planner="llm",
        llm_transport=fake_transport(REVENUE_BY_CATEGORY),
    )
    assert answer.planner.startswith("llm (ollama:")
    assert answer.planner_note is None
    assert answer.rows[0][0] == "Electronics"
    assert "fct_order_items" in answer.sql


def test_llm_plan_with_filter_and_quarter(warehouse):
    db_path, _counts = warehouse
    plan = dict(
        REVENUE_BY_CATEGORY,
        filters={"region": "West"},
        period={"year": None, "month": None, "month_number": None,
                "quarter": {"year": 2025, "quarter": 4},
                "compare_years": None},
    )
    answer = ask("West revenue by category last quarter", db_path,
                 planner="llm", llm_transport=fake_transport(plan))
    assert answer.planner.startswith("llm")
    assert "'West'" in answer.sql
    assert answer.rows[0][0] == "Electronics"


def test_invalid_metric_is_rejected_not_guessed():
    layer = load_semantic()
    with pytest.raises(LLMPlannerError):
        plan_from_llm_dict(
            {"metric": "profit_margin", "dimension": "category"},
            "Profit by category", layer,
        )


def test_invalid_metric_falls_back_to_rules(warehouse):
    db_path, _counts = warehouse
    answer = ask(
        "Revenue by category", db_path, planner="llm",
        llm_transport=fake_transport(
            {"metric": "profit_margin", "dimension": "category"}
        ),
    )
    assert answer.planner == "rules"
    assert "Rule-based planner answered" in answer.planner_note
    assert answer.rows[0][0] == "Electronics"


def test_sql_in_plan_is_rejected():
    layer = load_semantic()
    with pytest.raises(LLMPlannerError):
        plan_from_llm_dict(
            {"metric": "revenue", "dimension": "category",
             "sql": "SELECT * FROM fct_order_items"},
            "Revenue by category", layer,
        )


def test_unknown_filter_value_is_rejected():
    layer = load_semantic()
    with pytest.raises(LLMPlannerError):
        plan_from_llm_dict(
            {"metric": "revenue", "dimension": "category",
             "filters": {"region": "Atlantis"}},
            "Revenue by category in Atlantis", layer,
        )


def test_malformed_json_falls_back_to_rules(warehouse):
    db_path, _counts = warehouse
    answer = ask(
        "Revenue by category", db_path, planner="llm",
        llm_transport=fake_transport("Sure! Here is your answer..."),
    )
    assert answer.planner == "rules"
    assert answer.planner_note is not None
    assert answer.rows[0][0] == "Electronics"


def test_parse_plan_json_accepts_code_fence():
    data = parse_plan_json('```json\n{"metric": "revenue"}\n```')
    assert data == {"metric": "revenue"}


def test_unsupported_intent_refused_before_model_is_asked(warehouse):
    db_path, _counts = warehouse

    def exploding_transport(prompt, config):
        raise AssertionError("model should not be asked")

    with pytest.raises(UnsupportedQuestion):
        ask("Which customers will churn?", db_path, planner="llm",
            llm_transport=exploding_transport)


def test_model_unsupported_is_refused_in_llm_mode(warehouse):
    db_path, _counts = warehouse
    with pytest.raises(UnsupportedQuestion):
        ask("Tell me something interesting", db_path, planner="llm",
            llm_transport=fake_transport({"unsupported": True}))


def test_unreachable_ollama_falls_back_to_rules(warehouse):
    db_path, _counts = warehouse

    def unreachable(prompt, config):
        raise urllib.error.URLError("connection refused")

    answer = ask("Revenue by category", db_path, planner="llm",
                 llm_transport=unreachable)
    assert answer.planner == "rules"
    assert "LLM planner unavailable" in answer.planner_note
    assert answer.rows[0][0] == "Electronics"


def test_auto_without_env_uses_rules(warehouse, monkeypatch):
    monkeypatch.delenv("ASK_WAREHOUSE_LLM", raising=False)
    db_path, _counts = warehouse
    answer = ask("Revenue by category", db_path, planner="auto")
    assert answer.planner == "rules"
    assert answer.planner_note is None


def test_auto_with_env_uses_llm(warehouse, monkeypatch):
    monkeypatch.setenv("ASK_WAREHOUSE_LLM", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5")
    db_path, _counts = warehouse
    answer = ask(
        "Which categories made the most money?", db_path, planner="auto",
        llm_transport=fake_transport(REVENUE_BY_CATEGORY),
    )
    assert answer.planner == "llm (ollama:qwen2.5)"


def test_llm_config_from_env():
    assert llm_config_from_env({}) is None
    config = llm_config_from_env({"ASK_WAREHOUSE_LLM": "ollama"})
    assert config.model == "llama3.1"
    assert config.host == "http://localhost:11434"
    config = llm_config_from_env({
        "ASK_WAREHOUSE_LLM": "ollama",
        "OLLAMA_MODEL": "qwen2.5",
        "OLLAMA_HOST": "http://localhost:9999/",
    })
    assert config.model == "qwen2.5"
    assert config.host == "http://localhost:9999"


def test_ranking_without_dimension_is_rejected():
    layer = load_semantic()
    with pytest.raises(LLMPlannerError):
        plan_question_llm(
            "Top 5 by revenue", layer,
            transport=fake_transport(
                {"metric": "revenue", "dimension": None, "top_n": 5}
            ),
        )
