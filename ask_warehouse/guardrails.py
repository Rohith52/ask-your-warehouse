"""Read-only SQL checks that run before anything touches DuckDB.

The planner only builds SQL from the semantic layer, so these checks
should never fire in normal use. They exist so a bad plan (or a future
LLM planner) cannot read raw tables or change data.
"""

import re

ALLOWED_TABLES = {"fct_order_items", "dim_products", "dim_customers"}

BLOCKED_KEYWORDS = {
    "insert", "update", "delete", "drop", "alter", "create", "truncate",
    "copy", "attach", "detach", "pragma", "export", "import", "install",
    "load", "grant", "revoke", "vacuum", "checkpoint", "union",
    "intersect", "except", "call",
}

MAX_LIMIT = 500


class UnsafeSQL(ValueError):
    pass


def validate_sql(sql: str) -> str:
    """Return the SQL if it is a safe read-only SELECT, else raise."""
    if not sql or not sql.strip():
        raise UnsafeSQL("Empty SQL.")
    cleaned = sql.strip().rstrip(";").strip()
    if ";" in cleaned:
        raise UnsafeSQL("Only one statement is allowed.")
    if "--" in cleaned or "/*" in cleaned:
        raise UnsafeSQL("SQL comments are not allowed.")
    lowered = cleaned.lower()
    if not lowered.startswith("select "):
        raise UnsafeSQL("Only SELECT statements are allowed.")
    words = set(re.findall(r"[a-z_]+", lowered))
    blocked = words & BLOCKED_KEYWORDS
    if blocked:
        raise UnsafeSQL(f"Blocked keyword in SQL: {sorted(blocked)[0]}")
    # EXTRACT(MONTH FROM order_date) is a date part, not a table read,
    # so blank those out before scanning for FROM/JOIN tables.
    without_extract = re.sub(
        r"extract\s*\(\s*[a-z]+\s+from\s+[a-z_][a-z0-9_]*\s*\)", "extract()", lowered
    )
    tables = re.findall(r"\b(?:from|join)\s+([a-z_][a-z0-9_]*)", without_extract)
    if not tables:
        raise UnsafeSQL("SQL does not read from a table.")
    for table in tables:
        if table not in ALLOWED_TABLES:
            raise UnsafeSQL(f"Table is not on the allowlist: {table}")
    match = re.search(r"\blimit\s+(\d+)\s*$", lowered)
    if not match:
        raise UnsafeSQL("SQL must end with a LIMIT.")
    if int(match.group(1)) > MAX_LIMIT:
        raise UnsafeSQL(f"LIMIT is too large (max {MAX_LIMIT}).")
    return cleaned


def ensure_limit(sql: str, limit: int = 100) -> str:
    cleaned = sql.strip().rstrip(";").strip()
    if re.search(r"\blimit\s+\d+\s*$", cleaned.lower()):
        return cleaned
    return f"{cleaned} LIMIT {min(limit, MAX_LIMIT)}"
