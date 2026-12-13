import pytest

from tests.database_url import checked_database_url


@pytest.mark.parametrize("target", ["main", "demo_test?dbname=main", "demo_test?database=main"])
def test_rejects_non_test_or_overridden_database(target):
    with pytest.raises(ValueError):
        checked_database_url(f"postgresql+psycopg://localhost/{target}")


def test_accepts_dedicated_test_database():
    url = checked_database_url("postgresql+psycopg://localhost:55432/demo_test")
    assert url.database == "demo_test"
