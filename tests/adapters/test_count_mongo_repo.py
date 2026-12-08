"""Unit tests for CountMongoDBRepo's client lifecycle. MongoClient is replaced, so no server is needed."""
from unittest.mock import MagicMock, call

import pytest
from pymongo.errors import DuplicateKeyError

from counter.adapters import count_repo
from counter.adapters.count_repo import CountMongoDBRepo
from counter.domain.models import ObjectCount


@pytest.fixture
def mongo_client_class(monkeypatch):
    """Replace MongoClient in the adapter module with a mock class and return it."""
    client_class = MagicMock(name='MongoClient')
    monkeypatch.setattr(count_repo, 'MongoClient', client_class)
    return client_class


def test_one_client_is_created_and_reused_by_every_call(mongo_client_class):
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.update_values([ObjectCount('cat', 1)])
    repo.read_values()
    repo.update_values([ObjectCount('dog', 2)])
    repo.read_values(['cat'])

    mongo_client_class.assert_called_once()


def test_client_gets_connection_settings_and_server_timeout(mongo_client_class):
    CountMongoDBRepo('mongo.example', 27018, 'counter_db', timeout_seconds=2.5)

    mongo_client_class.assert_called_once_with('mongo.example', 27018, serverSelectionTimeoutMS=2500)


def test_calls_use_the_counter_collection_of_the_configured_database(mongo_client_class):
    client = mongo_client_class.return_value
    collection = client.__getitem__.return_value.counter
    collection.find.return_value = [{'object_class': 'cat', 'count': 3}]
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.update_values([ObjectCount('cat', 1)])
    result = repo.read_values(['cat'])

    client.__getitem__.assert_called_once_with('counter_db')
    collection.update_one.assert_called_once_with(
        {'object_class': 'cat'}, {'$inc': {'count': 1}}, upsert=True)
    collection.find.assert_called_once_with({'object_class': {'$in': ['cat']}})
    assert result == [ObjectCount('cat', 3)]


def collection_of(mongo_client_class):
    return mongo_client_class.return_value.__getitem__.return_value.counter


def test_unique_index_is_not_created_at_startup(mongo_client_class):
    CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    collection_of(mongo_client_class).create_index.assert_not_called()


def test_unique_index_on_object_class_is_created_once_on_first_use(mongo_client_class):
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.read_values()
    repo.update_values([ObjectCount('cat', 1)])
    repo.update_values([ObjectCount('dog', 1)])

    collection_of(mongo_client_class).create_index.assert_called_once_with('object_class', unique=True)


def test_upsert_is_retried_once_when_a_concurrent_insert_won(mongo_client_class):
    collection = collection_of(mongo_client_class)
    collection.update_one.side_effect = [DuplicateKeyError('E11000 duplicate key'), None]
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.update_values([ObjectCount('cat', 2)])

    expected = call({'object_class': 'cat'}, {'$inc': {'count': 2}}, upsert=True)
    assert collection.update_one.call_args_list == [expected, expected]


def test_a_second_duplicate_key_error_is_raised(mongo_client_class):
    collection_of(mongo_client_class).update_one.side_effect = DuplicateKeyError('E11000 duplicate key')
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    with pytest.raises(DuplicateKeyError):
        repo.update_values([ObjectCount('cat', 1)])


def test_close_closes_the_client(mongo_client_class):
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.close()

    mongo_client_class.return_value.close.assert_called_once()
