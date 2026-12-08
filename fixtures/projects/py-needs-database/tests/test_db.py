import os


def test_database_url():
    url = os.environ["DATABASE_URL"]
    assert url.startswith("postgres")
