"""Run the evaluation question set and print a pass/fail line per case.

Usage:
    python scripts/run_eval.py                  rules planner (default)
    python scripts/run_eval.py --planner llm    local Ollama planner

Exits non-zero if any case fails, so it can sit in CI next to pytest.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ask_warehouse.evaluation import run_evaluation


def main():
    parser = argparse.ArgumentParser(description="Run the evaluation set.")
    parser.add_argument(
        "--planner", choices=["rules", "llm"], default="rules",
        help="rules (default, deterministic) or llm (local Ollama)",
    )
    args = parser.parse_args()
    print(f"Planner: {args.planner}")
    results = run_evaluation(planner=args.planner)
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        print(f"{status}  {result.question}")
        for failure in result.failures:
            print(f"      {failure}")
    passed = sum(result.passed for result in results)
    print(f"\n{passed}/{len(results)} cases passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
