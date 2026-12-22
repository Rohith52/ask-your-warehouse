import pytest

from ask_warehouse.build import build_warehouse


@pytest.fixture(scope="session")
def warehouse(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("warehouse") / "test.duckdb"
    counts = build_warehouse(db_path)
    return db_path, counts
