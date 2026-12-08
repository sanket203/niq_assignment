from typing import List

from psycopg_pool import ConnectionPool
from pymongo import MongoClient

from counter.domain.models import ObjectCount
from counter.domain.ports import ObjectCountRepo


class CountInMemoryRepo(ObjectCountRepo):

    def __init__(self):
        self.store = dict()

    def read_values(self, object_classes: List[str] = None) -> List[ObjectCount]:
        if object_classes is None:
            return list(self.store.values())

        return [self.store.get(object_class) for object_class in object_classes]

    def update_values(self, new_values: List[ObjectCount]):
        for new_object_count in new_values:
            key = new_object_count.object_class
            try:
                stored_object_count = self.store[key]
                self.store[key] = ObjectCount(key, stored_object_count.count + new_object_count.count)
            except KeyError:
                self.store[key] = ObjectCount(key, new_object_count.count)


class CountMongoDBRepo(ObjectCountRepo):

    def __init__(self, host, port, database):
        self.__host = host
        self.__port = port
        self.__database = database

    def __get_counter_col(self):
        client = MongoClient(self.__host, self.__port)
        db = client[self.__database]
        counter_col = db.counter
        return counter_col

    def read_values(self, object_classes: List[str] = None) -> List[ObjectCount]:
        counter_col = self.__get_counter_col()
        query = {"object_class": {"$in": object_classes}} if object_classes else None
        counters = counter_col.find(query)
        object_counts = []
        for counter in counters:
            object_counts.append(ObjectCount(counter['object_class'], counter['count']))
        return object_counts

    def update_values(self, new_values: List[ObjectCount]):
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
        self.__pool = ConnectionPool(dsn, min_size=1, max_size=max_connections,
                                     timeout=timeout_seconds, open=True)

    def read_values(self, object_classes: List[str] = None) -> List[ObjectCount]:
        with self.__pool.connection() as connection:
            if object_classes is None:
                rows = connection.execute(self._SELECT_ALL).fetchall()
            else:
                rows = connection.execute(self._SELECT_SOME, (object_classes,)).fetchall()
        return [ObjectCount(object_class, count) for object_class, count in rows]

    def update_values(self, new_values: List[ObjectCount]):
        # Sorting gives every transaction the same row-locking order, which prevents deadlocks
        # between concurrent requests that update the same classes.
        rows = sorted((value.object_class, value.count) for value in new_values)
        if not rows:
            return
        with self.__pool.connection() as connection:  # one transaction, committed on exit
            connection.cursor().executemany(self._UPSERT, rows)

    def close(self) -> None:
        self.__pool.close()
