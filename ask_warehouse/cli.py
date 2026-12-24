"""Command line entry point.

    python -m ask_warehouse build
    python -m ask_warehouse "Revenue by category"
    python -m ask_warehouse ask "Top 5 products by revenue"
    python -m ask_warehouse --planner llm "Which categories made the most money?"
    python -m ask_warehouse examples
"""

import argparse
import sys
from pathlib import Path

from .agent import ask, format_value
from .build import build_warehouse
from .paths import DEFAULT_DB
from .planner import EXAMPLE_QUESTIONS, UnsupportedQuestion


def _print_table(columns, rows):
    text_rows = [[str(value) for value in row] for row in rows]
    widths = [
        max(len(str(columns[i])), *(len(row[i]) for row in text_rows))
        if text_rows else len(str(columns[i]))
        for i in range(len(columns))
    ]
    print("  ".join(str(columns[i]).ljust(widths[i]) for i in range(len(columns))))
    print("  ".join("-" * widths[i] for i in range(len(columns))))
    for row in text_rows:
        print("  ".join(row[i].ljust(widths[i]) for i in range(len(columns))))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="ask_warehouse",
        description="Ask English questions over a governed DuckDB warehouse.",
    )
    parser.add_argument(
        "words", nargs="*",
        help='A question, or one of: build, examples, ask "question"',
    )
    parser.add_argument("--db", default=str(DEFAULT_DB), help="DuckDB file path")
    parser.add_argument(
        "--planner", choices=["auto", "rules", "llm"], default="auto",
        help="auto: LLM if ASK_WAREHOUSE_LLM=ollama, else rules. "
             "llm: local Ollama plan, with rules fallback. rules: no LLM.",
    )
    args = parser.parse_args(argv)
    db_path = Path(args.db)
    words = args.words

    if not words or words == ["examples"]:
        print("Try one of these:")
        for question in EXAMPLE_QUESTIONS:
            print(f"  python -m ask_warehouse \"{question}\"")
        return 0

    if words == ["build"]:
        counts = build_warehouse(db_path)
        print(f"Warehouse built at {db_path}")
        for table, count in counts.items():
            print(f"  {table}: {count:,}")
        return 0

    if words[0] == "ask":
        words = words[1:]
    question = " ".join(words)
    if not db_path.exists():
        print("No warehouse yet, building the sample data first...")
        build_warehouse(db_path)
    try:
        answer = ask(question, db_path, planner=args.planner)
    except UnsupportedQuestion as error:
        print(error, file=sys.stderr)
        return 2

    print(answer.summary)
    print()
    display_rows = [
        tuple(row[:-1]) + (format_value(row[-1], answer.metric_format),)
        for row in answer.rows
    ]
    _print_table(answer.columns, display_rows)
    print()
    print("SQL:")
    print(f"  {answer.sql}")
    print(f"Source: {', '.join(answer.source_tables)}")
    print(f"Metric: {answer.metric_label} - {answer.metric_description}")
    print(f"Planner: {answer.planner}")
    if answer.planner_note:
        print(f"Note: {answer.planner_note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
