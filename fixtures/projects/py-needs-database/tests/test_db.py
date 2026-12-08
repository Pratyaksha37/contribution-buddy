import os
import socket
from urllib.parse import urlparse


def test_database_is_reachable():
    url = urlparse(os.environ["DATABASE_URL"])
    assert url.scheme.startswith("postgres")
    # A real PostgreSQL server must be listening; a made-up URL is not enough.
    with socket.create_connection((url.hostname or "localhost", url.port or 5432), timeout=3):
        pass
