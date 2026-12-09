"""Integration tests for CountPostgresRepo against a real PostgreSQL server.

Run with `pytest -m integration`. They use the PostgreSQL from compose.dev.yaml
(`docker compose -f compose.dev.yaml up -d --wait`), or the server in POSTGRES_TEST_DSN.
Each test gets its own temporary schema, so the tests never touch the application's data.
"""
import os
import random
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from counter.adapters.count_repo import CountPostgresRepo
from counter.domain.models import ObjectCount

pytestmark = pytest.mark.integration

SCHEMA_FILE = Path(__file__).parents[2] / "db" / "postgres" / "001_create_object_counts.sql"
# The development database from compose.dev.yaml (local, throwaway credentials).
DEFAULT_DSN = "postgresql://counter:counter@localhost:5433/counter"


@pytest.fixture(scope="module")
def dsn():
    """The server to test against; fails (not skips) if it cannot be reached."""
    dsn = os.environ.get("POSTGRES_TEST_DSN", DEFAULT_DSN)
    try:
        psycopg.connect(dsn, connect_timeout=3).close()
    except psycopg.OperationalError as error:
        pytest.fail(f"cannot reach PostgreSQL: {error}\nStart it with "
                    "`docker compose -f compose.dev.yaml up -d --wait`, or set POSTGRES_TEST_DSN.", pytrace=False)
    return dsn


@pytest.fixture
def repo(dsn):
    schema = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(f"CREATE SCHEMA {schema}")
        connection.execute(f"SET search_path TO {schema}")
        connection.execute(SCHEMA_FILE.read_text())

    repo = CountPostgresRepo(make_conninfo(dsn, options=f"-c search_path={schema}"), max_connections=20)
    yield repo

    repo.close()
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(f"DROP SCHEMA {schema} CASCADE")


def test_reads_nothing_from_empty_repo(repo):
    assert repo.read_values() == []


def test_stores_new_counts(repo):
    repo.update_values([ObjectCount("cat", 2), ObjectCount("dog", 1)])

    assert repo.read_values() == [ObjectCount("cat", 2), ObjectCount("dog", 1)]


def test_adds_to_existing_counts(repo):
    repo.update_values([ObjectCount("cat", 2)])
    repo.update_values([ObjectCount("cat", 3), ObjectCount("dog", 1)])

    assert repo.read_values() == [ObjectCount("cat", 5), ObjectCount("dog", 1)]


def test_reads_only_requested_classes_and_omits_unknown_ones(repo):
    repo.update_values([ObjectCount("cat", 2), ObjectCount("dog", 1)])

    assert repo.read_values(["dog", "unicorn"]) == [ObjectCount("dog", 1)]


def test_reads_nothing_for_empty_class_list(repo):
    repo.update_values([ObjectCount("cat", 2)])

    assert repo.read_values([]) == []


def test_ignores_empty_update(repo):
    repo.update_values([])

    assert repo.read_values() == []


def test_concurrent_updates_are_not_lost(repo):
    classes = ["cat", "dog", "cup", "car", "person"]
    requests = 200

    def one_request(_):
        # Each request updates all classes in a different order, which would deadlock or lose
        # counts without database-side increments and a consistent locking order.
        repo.update_values([ObjectCount(object_class, 1) for object_class in random.sample(classes, len(classes))])

    with ThreadPoolExecutor(max_workers=16) as executor:
        list(executor.map(one_request, range(requests)))

    assert repo.read_values() == sorted((ObjectCount(c, requests) for c in classes), key=lambda c: c.object_class)
