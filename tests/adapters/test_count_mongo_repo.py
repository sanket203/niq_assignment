"""Unit tests for CountMongoDBRepo. MongoClient is replaced, so no server is needed."""
from unittest.mock import MagicMock

import pytest
from pymongo import UpdateOne
from pymongo.errors import BulkWriteError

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
    collection.bulk_write.assert_called_once_with([upsert('cat', 1)], ordered=False)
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


def upsert(object_class, count):
    return UpdateOne({'object_class': object_class}, {'$inc': {'count': count}}, upsert=True)


def bulk_write_error(*write_errors):
    """A BulkWriteError whose writeErrors are (index, code) pairs."""
    return BulkWriteError({'writeErrors': [{'index': index, 'code': code, 'errmsg': 'error'}
                                           for index, code in write_errors],
                           'writeConcernErrors': []})


def test_all_classes_are_sent_in_one_bulk_write(mongo_client_class):
    collection = collection_of(mongo_client_class)
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.update_values([ObjectCount('dog', 2), ObjectCount('cat', 1), ObjectCount('cup', 3)])

    collection.bulk_write.assert_called_once_with(
        [upsert('cat', 1), upsert('cup', 3), upsert('dog', 2)], ordered=False)
    collection.update_one.assert_not_called()


def test_counts_for_the_same_class_are_summed_into_one_upsert(mongo_client_class):
    collection = collection_of(mongo_client_class)
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.update_values([ObjectCount('cat', 1), ObjectCount('dog', 1), ObjectCount('cat', 2)])

    collection.bulk_write.assert_called_once_with([upsert('cat', 3), upsert('dog', 1)], ordered=False)


def test_no_values_sends_nothing(mongo_client_class):
    collection = collection_of(mongo_client_class)
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.update_values([])

    collection.bulk_write.assert_not_called()


def test_only_upserts_that_lost_an_insert_race_are_retried(mongo_client_class):
    collection = collection_of(mongo_client_class)
    collection.bulk_write.side_effect = [bulk_write_error((1, 11000)), None]
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.update_values([ObjectCount('cat', 1), ObjectCount('dog', 2), ObjectCount('cup', 3)])

    retry = collection.bulk_write.call_args_list[1]
    assert collection.bulk_write.call_count == 2
    assert retry.args == ([upsert('cup', 3)],)  # sorted: cat, cup, dog -> index 1 is cup
    assert retry.kwargs == {'ordered': False}


def test_a_second_failure_is_raised(mongo_client_class):
    collection = collection_of(mongo_client_class)
    collection.bulk_write.side_effect = bulk_write_error((0, 11000))
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    with pytest.raises(BulkWriteError):
        repo.update_values([ObjectCount('cat', 1)])
    assert collection.bulk_write.call_count == 2


def test_other_write_errors_are_raised_without_retry(mongo_client_class):
    collection = collection_of(mongo_client_class)
    collection.bulk_write.side_effect = bulk_write_error((0, 11000), (1, 121))  # 121: validation failed
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    with pytest.raises(BulkWriteError):
        repo.update_values([ObjectCount('cat', 1), ObjectCount('dog', 1)])
    assert collection.bulk_write.call_count == 1


def test_close_closes_the_client(mongo_client_class):
    repo = CountMongoDBRepo('mongo.example', 27017, 'counter_db')

    repo.close()

    mongo_client_class.return_value.close.assert_called_once()
