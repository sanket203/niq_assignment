"""Unit tests for CountInMemoryRepo, the default repository in dev and in the web app tests."""
import pytest

from counter.adapters.count_repo import CountInMemoryRepo
from counter.domain.models import ObjectCount


@pytest.fixture
def repo():
    return CountInMemoryRepo()


def test_starts_empty(repo):
    assert repo.read_values() == []


def test_new_classes_are_stored(repo):
    repo.update_values([ObjectCount('cat', 2), ObjectCount('dog', 1)])

    assert repo.read_values() == [ObjectCount('cat', 2), ObjectCount('dog', 1)]


def test_counts_are_added_to_existing_totals(repo):
    repo.update_values([ObjectCount('cat', 2)])
    repo.update_values([ObjectCount('cat', 3), ObjectCount('dog', 1)])

    assert repo.read_values() == [ObjectCount('cat', 5), ObjectCount('dog', 1)]


def test_empty_update_changes_nothing(repo):
    repo.update_values([ObjectCount('cat', 1)])

    repo.update_values([])

    assert repo.read_values() == [ObjectCount('cat', 1)]


def test_read_can_be_limited_to_some_classes(repo):
    repo.update_values([ObjectCount('cat', 2), ObjectCount('dog', 1), ObjectCount('car', 4)])

    assert repo.read_values(['dog', 'cat']) == [ObjectCount('dog', 1), ObjectCount('cat', 2)]


def test_unknown_class_reads_as_none(repo):
    """Current behaviour, unlike the MongoDB and PostgreSQL repositories, which leave unknown classes out."""
    repo.update_values([ObjectCount('cat', 2)])

    assert repo.read_values(['cat', 'unicorn']) == [ObjectCount('cat', 2), None]


def test_each_repository_has_its_own_totals():
    first, second = CountInMemoryRepo(), CountInMemoryRepo()

    first.update_values([ObjectCount('cat', 1)])

    assert second.read_values() == []
