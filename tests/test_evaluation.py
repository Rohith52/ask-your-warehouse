from ask_warehouse.evaluation import check_case, load_cases, run_evaluation


def test_eval_set_covers_supported_and_unsupported(warehouse):
    cases = load_cases()
    assert len(cases) >= 12
    assert any(case.get("unsupported") for case in cases)


def test_every_eval_case_passes(warehouse):
    db_path, _counts = warehouse
    results = run_evaluation(db_path)
    failures = {
        result.question: result.failures
        for result in results
        if not result.passed
    }
    assert failures == {}


def test_wrong_expected_value_is_reported(warehouse):
    db_path, _counts = warehouse
    case = {
        "question": "What was total revenue?",
        "rows": 1,
        "first_value": 1.0,
        "tolerance": 0.01,
    }
    failures = check_case(case, db_path)
    assert len(failures) == 1
    assert "expected first value" in failures[0]
