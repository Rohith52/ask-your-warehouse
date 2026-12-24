"""Run the evaluation question set and print a pass/fail line per case.

Usage:
    python scripts/run_eval.py

Exits non-zero if any case fails, so it can sit in CI next to pytest.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ask_warehouse.evaluation import run_evaluation


def main():
    results = run_evaluation()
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
