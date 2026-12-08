from collections import Counter
from typing import List

from psycopg_pool import ConnectionPool
from pymongo import MongoClient, UpdateOne
from pymongo.errors import BulkWriteError

from counter.domain.models import ObjectCount
from counter.domain.ports import ObjectCountRepo

DUPLICATE_KEY = 11000  # MongoDB error code for a unique index violation


class CountInMemoryRepo(ObjectCountRepo):
    """Keeps the running totals in a dict inside the process.

    The default for ENV=dev and used by the tests. Totals are lost on restart and are not shared
    between processes.
    """

    def __init__(self):
        """Start with an empty in-process store (lost when the process exits).

        In: nothing. Out: none.
        """
        self.store = dict()

    def read_values(self, object_classes: List[str] = None) -> List[ObjectCount]:
        """Return the stored totals.

        In: optional list of class names (None = all). Out: list of ObjectCount; None for an unknown class.
        """
        if object_classes is None:
            return list(self.store.values())

        return [self.store.get(object_class) for object_class in object_classes]

    def update_values(self, new_values: List[ObjectCount]):
        """Add each new count to its class's total, creating the class if new.

        In: list of ObjectCount. Out: none.
        """
        for new_object_count in new_values:
            key = new_object_count.object_class
            try:
                stored_object_count = self.store[key]
                self.store[key] = ObjectCount(key, stored_object_count.count + new_object_count.count)
            except KeyError:
                self.store[key] = ObjectCount(key, new_object_count.count)


class CountMongoDBRepo(ObjectCountRepo):
    """Stores the running totals in MongoDB, one document per class in the `counter` collection.

    Counts are incremented by the database ($inc with upsert). One client, with its own connection
    pool, is created with the repository and reused by every call. A unique index on object_class
    guarantees one document per class, even when concurrent requests insert the same new class.
    """

    def __init__(self, host, port, database, timeout_seconds: float = 5.0):
        """Create the MongoDB client used for the lifetime of the repository.

        The client connects in the background, so the application starts even if MongoDB is
        briefly unavailable; a call fails after `timeout_seconds` if no server can be reached.

        In: host, port, database name, seconds to wait for a server. Out: none.
        """
        self.__client = MongoClient(host, port, serverSelectionTimeoutMS=int(timeout_seconds * 1000))
        self.__counter_col = self.__client[database].counter
        self.__index_ready = False

    def __ensure_unique_index(self):
        """Create the unique index on object_class once, on first use, so startup never waits for MongoDB.

        create_index does nothing if the index already exists, so a race between threads is harmless.
        Fails with DuplicateKeyError if the collection already holds duplicate classes; they must be
        merged by hand first.

        In: nothing. Out: none.
        """
        if not self.__index_ready:
            self.__counter_col.create_index('object_class', unique=True)
            self.__index_ready = True

    def read_values(self, object_classes: List[str] = None) -> List[ObjectCount]:
        """Read the totals from MongoDB.

        In: optional list of class names (None or empty = all). Out: list of ObjectCount; unknown classes omitted.
        """
        self.__ensure_unique_index()
        query = {"object_class": {"$in": object_classes}} if object_classes else None
        counters = self.__counter_col.find(query)
        object_counts = []
        for counter in counters:
            object_counts.append(ObjectCount(counter['object_class'], counter['count']))
        return object_counts

    def update_values(self, new_values: List[ObjectCount]):
        """Add each count to its class's total with atomic $inc upserts, all sent in one bulk write.

        Counts for the same class are summed first, so each class is one upsert.

        In: list of ObjectCount. Out: none.
        """
        totals = Counter()
        for value in new_values:
            totals[value.object_class] += value.count
        if not totals:
            return  # bulk_write rejects an empty list
        self.__ensure_unique_index()
        upserts = [UpdateOne({'object_class': object_class}, {'$inc': {'count': count}}, upsert=True)
                   for object_class, count in sorted(totals.items())]
        try:
            self.__counter_col.bulk_write(upserts, ordered=False)
        except BulkWriteError as error:
            self.__counter_col.bulk_write(self.__lost_insert_races(upserts, error), ordered=False)

    @staticmethod
    def __lost_insert_races(upserts: List[UpdateOne], error: BulkWriteError) -> List[UpdateOne]:
        """Return the upserts to retry after a bulk write, or re-raise if any failure is not retryable.

        When two upserts of a new class race, the unique index rejects the second insert with a
        duplicate key error (code 11000). MongoDB 4.2+ already retries such upserts on the server
        (equality match on the unique field, which the update does not change); this retry is a
        fallback for cases the server does not cover. The document exists by then, so the retry is a
        plain update. The write is unordered, so the other upserts were applied and are not resent.

        In: the upserts sent, the BulkWriteError. Out: the upserts that lost an insert race.
        """
        write_errors = error.details.get('writeErrors', [])
        if error.details.get('writeConcernErrors') or not write_errors \
                or any(write_error['code'] != DUPLICATE_KEY for write_error in write_errors):
            raise error
        return [upserts[write_error['index']] for write_error in write_errors]

    def close(self) -> None:
        """Close the MongoDB client and its connections.

        In: nothing. Out: none.
        """
        self.__client.close()


class CountPostgresRepo(ObjectCountRepo):
    """Stores the running totals in PostgreSQL (table: db/postgres/001_create_object_counts.sql).

    Counts are incremented by the database itself (INSERT ... ON CONFLICT DO UPDATE), so concurrent
    requests never overwrite each other's updates.
    """

    _UPSERT = """
        INSERT INTO object_counts (object_class, count) VALUES (%s, %s)
        ON CONFLICT (object_class) DO UPDATE SET count = object_counts.count + EXCLUDED.count
    """
    _SELECT_ALL = "SELECT object_class, count FROM object_counts ORDER BY object_class"
    _SELECT_SOME = ("SELECT object_class, count FROM object_counts "
                    "WHERE object_class = ANY(%s) ORDER BY object_class")

    def __init__(self, dsn: str, max_connections: int = 10, timeout_seconds: float = 5.0):
        # One pool for the lifetime of the repository. Connections are opened in the background,
        # so the application starts even if the database is briefly unavailable.
        """Open a connection pool to PostgreSQL.

        In: DSN, maximum pool size, seconds to wait for a connection. Out: none.
        """
        self.__pool = ConnectionPool(dsn, min_size=1, max_size=max_connections,
                                     timeout=timeout_seconds, open=True)

    def read_values(self, object_classes: List[str] = None) -> List[ObjectCount]:
        """Read the totals from PostgreSQL, sorted by class name.

        In: optional list of class names (None = all). Out: list of ObjectCount; unknown classes omitted.
        """
        with self.__pool.connection() as connection:
            if object_classes is None:
                rows = connection.execute(self._SELECT_ALL).fetchall()
            else:
                rows = connection.execute(self._SELECT_SOME, (object_classes,)).fetchall()
        return [ObjectCount(object_class, count) for object_class, count in rows]

    def update_values(self, new_values: List[ObjectCount]):
        # Sorting gives every transaction the same row-locking order, which prevents deadlocks
        # between concurrent requests that update the same classes.
        """Add each count to its class's total, all in one transaction.

        psycopg's executemany sends the upserts in pipeline mode, so all classes go to the server in
        one round trip rather than one per class.

        In: list of ObjectCount. Out: none.
        """
        rows = sorted((value.object_class, value.count) for value in new_values)
        if not rows:
            return
        with self.__pool.connection() as connection:  # one transaction, committed on exit
            connection.cursor().executemany(self._UPSERT, rows)

    def close(self) -> None:
        """Close the connection pool.

        In: nothing. Out: none.
        """
        self.__pool.close()
