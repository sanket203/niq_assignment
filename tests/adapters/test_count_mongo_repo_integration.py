"""Integration tests for CountMongoDBRepo against a real MongoDB.

Run with `pytest -m integration`. They use the MongoDB from compose.dev.yaml
(`docker compose -f compose.dev.yaml up -d --wait`), or the server in MONGO_TEST_HOST and
MONGO_TEST_PORT. Each test uses its own throwaway database, dropped afterwards.
"""
import os
import threading
import uuid

import pytest
from pymongo import MongoClient, monitoring
from pymongo.errors import PyMongoError

from counter.adapters.count_repo import CountMongoDBRepo
from counter.domain.models import ObjectCount

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def server():
    """(host, port) of the server to test against; fails (not skips) if it cannot be reached."""
    host = os.environ.get("MONGO_TEST_HOST", "localhost")
    port = int(os.environ.get("MONGO_TEST_PORT", 27017))
    client = MongoClient(host, port, serverSelectionTimeoutMS=3000)
    try:
        client.admin.command("ping")
    except PyMongoError as error:
        pytest.fail(f"cannot reach MongoDB at {host}:{port}: {error}\nStart it with "
                    "`docker compose -f compose.dev.yaml up -d --wait`, or set MONGO_TEST_HOST/MONGO_TEST_PORT.",
                    pytrace=False)
    finally:
        client.close()
    return host, port


@pytest.fixture
def database(server):
    """Name of a fresh database; dropped after the test."""
    name = f"test_{uuid.uuid4().hex}"
    yield name
    admin = MongoClient(*server)
    admin.drop_database(name)
    admin.close()


class CommandRecorder(monitoring.CommandListener):
    """Records the names of commands sent to MongoDB while `recording` is set.

    pymongo listeners are process-wide and cannot be removed, so it is registered once and idle
    outside the test that uses it.
    """
    recording = False
    commands = []

    def started(self, event):
        if self.recording:
            self.commands.append(event.command_name)

    def succeeded(self, event):
        pass

    def failed(self, event):
        pass


RECORDER = CommandRecorder()
monitoring.register(RECORDER)  # applies to clients created after this point


def make_repo(server, database):
    return CountMongoDBRepo(*server, database)


def test_counts_accumulate_across_updates(server, database):
    repo = make_repo(server, database)

    repo.update_values([ObjectCount("cat", 1), ObjectCount("dog", 2)])
    repo.update_values([ObjectCount("cat", 3)])

    assert sorted(repo.read_values(), key=lambda c: c.object_class) == [
        ObjectCount("cat", 4), ObjectCount("dog", 2)]
    repo.close()


def test_concurrent_first_inserts_create_one_document_per_class(server, database):
    """Many writers add the same new classes at once. Before the unique index this left
    duplicate documents (about 30 of 200 classes per run on MongoDB 9)."""
    writers, classes = 16, 200
    repos = [make_repo(server, database) for _ in range(writers)]  # separate clients, like separate processes
    start = threading.Barrier(writers)
    errors = []

    def write(repo):
        try:
            for i in range(classes):
                if i % 20 == 0:
                    start.wait()  # line the writers up so they race on the same new classes
                repo.update_values([ObjectCount(f"class{i}", 1)])
        except Exception as error:  # surfaced by the assertion below
            errors.append(error)
            start.abort()

    threads = [threading.Thread(target=write, args=(repo,)) for repo in repos]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    totals = repos[0].read_values()
    assert len(totals) == classes, "duplicate documents for some classes"
    assert all(total.count == writers for total in totals)
    for repo in repos:
        repo.close()


def test_one_update_command_for_many_classes(server, database):
    repo = make_repo(server, database)
    repo.read_values()  # first use creates the index; keep it out of the count
    RECORDER.commands.clear()

    RECORDER.recording = True
    try:
        repo.update_values([ObjectCount(f"class{i}", 1) for i in range(10)])
    finally:
        RECORDER.recording = False

    assert RECORDER.commands == ["update"]
    assert len(repo.read_values()) == 10
    repo.close()
