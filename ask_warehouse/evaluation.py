"""Run the fixed question set in eval/questions.json and check answers.

Unit tests check that pieces behave. This checks the whole path the
way a person uses it: ask a question, compare the answer with the
number the sample data is known to produce. Because the seed is
fixed, a changed answer means the planner or a metric definition
moved, and I want to notice that on purpose.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from .agent import ask
from .paths import DEFAULT_DB, EVAL_FILE
from .planner import UnsupportedQuestion


@dataclass
class CaseResult:
    question: str
    failures: list

    @property
    def passed(self):
        return not self.failures


def load_cases(path=EVAL_FILE):
    data = json.loads(Path(path).read_text())
    return data["cases"]


def check_case(case, db_path=DEFAULT_DB, planner="rules", llm_transport=None):
    """Return a list of failure messages; empty means the case passed."""
    question = case["question"]
    try:
        answer = ask(question, db_path, planner=planner,
                      llm_transport=llm_transport)
    except UnsupportedQuestion:
        if case.get("unsupported"):
            return []
        return ["expected an answer, got 'unsupported question'"]

    if case.get("unsupported"):
        return [f"expected 'unsupported question', got: {answer.summary}"]

    failures = []
    if "rows" in case and len(answer.rows) != case["rows"]:
        failures.append(
            f"expected {case['rows']} rows, got {len(answer.rows)}"
        )
    if not answer.rows:
        return failures or ["expected rows, got none"]

    first = answer.rows[0]
    if "first_label" in case and str(first[0]) != case["first_label"]:
        failures.append(
            f"expected first row {case['first_label']!r}, got {first[0]!r}"
        )
    if "first_value" in case:
        value = first[-1]
        tolerance = case.get("tolerance", 0.01)
        if abs(value - case["first_value"]) > tolerance:
            failures.append(
                f"expected first value {case['first_value']}, got {value}"
            )
    if "summary_contains" in case and case["summary_contains"] not in answer.summary:
        failures.append(
            f"summary {answer.summary!r} does not contain "
            f"{case['summary_contains']!r}"
        )
    return failures


def run_evaluation(db_path=DEFAULT_DB, cases=None, planner="rules",
                   llm_transport=None):
    if cases is None:
        cases = load_cases()
    return [
        CaseResult(case["question"], check_case(case, db_path, planner, llm_transport))
        for case in cases
    ]
