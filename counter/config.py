"""Composition root: the only module that knows the concrete adapters.

The object detector and the count repository are chosen independently:

    OBJECT_DETECTOR = fake | tfs
    COUNT_REPO      = memory | mongo | postgres

ENV (dev | prod) is a shortcut that supplies defaults for both; an explicit
OBJECT_DETECTOR or COUNT_REPO overrides it.
"""
import os
from typing import Callable, TypeVar

from counter.adapters.count_repo import CountInMemoryRepo, CountMongoDBRepo, CountPostgresRepo
from counter.adapters.object_detector import FakeObjectDetector, TFSObjectDetector
from counter.domain.actions import CountDetectedObjects, FindDetectedObjects
from counter.domain.ports import ObjectCountRepo, ObjectDetector

T = TypeVar("T")

ENV_DEFAULTS = {
    "dev": {"OBJECT_DETECTOR": "fake", "COUNT_REPO": "memory"},
    "prod": {"OBJECT_DETECTOR": "tfs", "COUNT_REPO": "mongo"},
}


def _tfs_object_detector() -> TFSObjectDetector:
    return TFSObjectDetector(
        host=os.environ.get("TFS_HOST", "localhost"),
        port=int(os.environ.get("TFS_PORT", 8501)),
        model=os.environ.get("MODEL_NAME", "ssd_mobilenet_v2"),
    )


def _mongo_count_repo() -> CountMongoDBRepo:
    return CountMongoDBRepo(
        host=os.environ.get("MONGO_HOST", "localhost"),
        port=int(os.environ.get("MONGO_PORT", 27017)),
        database=os.environ.get("MONGO_DB", "prod_counter"),
    )


def _postgres_count_repo() -> CountPostgresRepo:
    dsn = os.environ.get("POSTGRES_DSN")
    if not dsn:
        raise ValueError("COUNT_REPO=postgres requires POSTGRES_DSN, "
                         "e.g. postgresql://user:password@localhost:5432/counter")
    return CountPostgresRepo(dsn)


OBJECT_DETECTORS: dict[str, Callable[[], ObjectDetector]] = {
    "fake": FakeObjectDetector,
    "tfs": _tfs_object_detector,
}

COUNT_REPOS: dict[str, Callable[[], ObjectCountRepo]] = {
    "memory": CountInMemoryRepo,
    "mongo": _mongo_count_repo,
    "postgres": _postgres_count_repo,
}


def _choose(setting: str, options: dict[str, T]) -> T:
    """Return the option named by the `setting` env var, falling back to the ENV default."""
    env = os.environ.get("ENV", "dev").lower()
    if env not in ENV_DEFAULTS:
        raise ValueError(f"Unknown ENV '{env}'. Expected one of: {', '.join(ENV_DEFAULTS)}")

    choice = os.environ.get(setting, ENV_DEFAULTS[env][setting]).lower()
    if choice not in options:
        raise ValueError(f"Unknown {setting} '{choice}'. Expected one of: {', '.join(options)}")
    return options[choice]


def get_object_detector() -> ObjectDetector:
    return _choose("OBJECT_DETECTOR", OBJECT_DETECTORS)()


def get_count_repo() -> ObjectCountRepo:
    return _choose("COUNT_REPO", COUNT_REPOS)()


def get_count_action() -> CountDetectedObjects:
    return CountDetectedObjects(get_object_detector(), get_count_repo())


def get_find_action() -> FindDetectedObjects:
    return FindDetectedObjects(get_object_detector())
