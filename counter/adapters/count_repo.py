from typing import List

from psycopg_pool import ConnectionPool
from pymongo import MongoClient

from counter.domain.models import ObjectCount
from counter.domain.ports import ObjectCountRepo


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

    Counts are incremented by the database ($inc with upsert). A new client is opened on every
    call, and there is no unique index on object_class, so two concurrent first inserts of the same
    class can create duplicate documents.
    """

    def __init__(self, host, port, database):
        """Remember the MongoDB connection settings; no connection is opened yet.

        In: host, port, database name. Out: none.
        """
        self.__host = host
        self.__port = port
        self.__database = database

    def __get_counter_col(self):
        """Open a new MongoDB client and return the 'counter' collection.

        In: nothing. Out: pymongo Collection (a new client on every call).
        """
        client = MongoClient(self.__host, self.__port)
        db = client[self.__database]
        counter_col = db.counter
        return counter_col

    def read_values(self, object_classes: List[str] = None) -> List[ObjectCount]:
        """Read the totals from MongoDB.

        In: optional list of class names (None or empty = all). Out: list of ObjectCount; unknown classes omitted.
        """
        counter_col = self.__get_counter_col()
        query = {"object_class": {"$in": object_classes}} if object_classes else None
        counters = counter_col.find(query)
        object_counts = []
        for counter in counters:
            object_counts.append(ObjectCount(counter['object_class'], counter['count']))
        return object_counts

    def update_values(self, new_values: List[ObjectCount]):
        """Add each count to its class's total with an atomic $inc upsert.

        In: list of ObjectCount. Out: none.
        """
        counter_col = self.__get_counter_col()
        for value in new_values:
            counter_col.update_one({'object_class': value.object_class}, {'$inc': {'count': value.count}}, upsert=True)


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
