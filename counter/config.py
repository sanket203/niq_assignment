"""Composition root: the only module that knows the concrete adapters.

The object detector and the count repository are chosen independently:

    OBJECT_DETECTOR = fake | tfs
    COUNT_REPO      = memory | mongo | postgres

DEBUG (true | false, also 1/0, on/off, yes/no) turns debug mode on: every
request saves annotated copies of the image under tmp/debug/.

ENV (dev | prod) is a shortcut that supplies defaults for all three; an explicit
OBJECT_DETECTOR, COUNT_REPO or DEBUG overrides it. Debug mode is on by default in
dev and off in prod, because it writes users' images to disk.
"""
import os
from typing import Callable, Optional, TypeVar

from counter.adapters.count_repo import CountInMemoryRepo, CountMongoDBRepo, CountPostgresRepo
from counter.adapters.debug_image_writer import PillowDebugImageWriter
from counter.adapters.object_detector import FakeObjectDetector, TFSObjectDetector
from counter.domain.actions import CountDetectedObjects, FindDetectedObjects
from counter.domain.ports import DebugImageWriter, ObjectCountRepo, ObjectDetector

T = TypeVar("T")

ENV_DEFAULTS = {
    "dev": {"OBJECT_DETECTOR": "fake", "COUNT_REPO": "memory", "DEBUG": "true"},
    "prod": {"OBJECT_DETECTOR": "tfs", "COUNT_REPO": "mongo", "DEBUG": "false"},
}


def _tfs_object_detector() -> TFSObjectDetector:
    """Build a TF Serving detector from TFS_HOST, TFS_PORT, MODEL_NAME and TFS_TIMEOUT.

    In: environment variables. Out: TFSObjectDetector; ValueError if TFS_TIMEOUT is not a positive number.
    """
    return TFSObjectDetector(
        host=os.environ.get("TFS_HOST", "localhost"),
        port=int(os.environ.get("TFS_PORT", 8501)),
        model=os.environ.get("MODEL_NAME", "ssd_mobilenet_v2"),
        timeout_seconds=_positive_number("TFS_TIMEOUT", 10.0),
    )


def _positive_number(variable: str, default: float) -> float:
    """Read a positive number from an environment variable.

    In: variable name, default. Out: float > 0; ValueError naming the variable otherwise.
    """
    raw = os.environ.get(variable, default)
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{variable} must be a positive number, got '{raw}'") from None
    if not value > 0:  # also rejects NaN
        raise ValueError(f"{variable} must be a positive number, got '{raw}'")
    return value


def _mongo_count_repo() -> CountMongoDBRepo:
    """Build a MongoDB repository from MONGO_HOST, MONGO_PORT and MONGO_DB.

    In: environment variables. Out: CountMongoDBRepo.
    """
    return CountMongoDBRepo(
        host=os.environ.get("MONGO_HOST", "localhost"),
        port=int(os.environ.get("MONGO_PORT", 27017)),
        database=os.environ.get("MONGO_DB", "prod_counter"),
    )


def _postgres_count_repo() -> CountPostgresRepo:
    """Build a PostgreSQL repository from POSTGRES_DSN.

    In: environment variable. Out: CountPostgresRepo; ValueError if POSTGRES_DSN is unset.
    """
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


DEBUG_MODES: dict[str, Callable[[], Optional[DebugImageWriter]]] = {
    **dict.fromkeys(["true", "1", "on", "yes"], PillowDebugImageWriter),
    **dict.fromkeys(["false", "0", "off", "no"], lambda: None),
}


def _choice(setting: str, options: dict[str, T]) -> str:
    """Return the name of the option chosen by the `setting` env var, falling back to the ENV default.

    In: env var name, dict of named options. Out: the option's name; ValueError if unknown.
    """
    env = os.environ.get("ENV", "dev").lower()
    if env not in ENV_DEFAULTS:
        raise ValueError(f"Unknown ENV '{env}'. Expected one of: {', '.join(ENV_DEFAULTS)}")

    choice = os.environ.get(setting, ENV_DEFAULTS[env][setting]).lower()
    if choice not in options:
        raise ValueError(f"Unknown {setting} '{choice}'. Expected one of: {', '.join(options)}")
    return choice


def _choose(setting: str, options: dict[str, T]) -> T:
    """Return the option chosen by the `setting` env var, falling back to the ENV default.

    In: env var name, dict of named options. Out: the chosen option; ValueError if unknown.
    """
    return options[_choice(setting, options)]


def describe() -> str:
    """Name the chosen adapters, for the start-up log. Holds no hosts, DSNs or credentials.

    In: environment variables. Out: e.g. 'OBJECT_DETECTOR=tfs COUNT_REPO=postgres DEBUG=false'.
    """
    settings = {"OBJECT_DETECTOR": OBJECT_DETECTORS, "COUNT_REPO": COUNT_REPOS, "DEBUG": DEBUG_MODES}
    return " ".join(f"{setting}={_choice(setting, options)}" for setting, options in settings.items())


def get_object_detector() -> ObjectDetector:
    """Create the detector chosen by OBJECT_DETECTOR (or the ENV default).

    In: environment variables. Out: ObjectDetector.
    """
    return _choose("OBJECT_DETECTOR", OBJECT_DETECTORS)()


def get_count_repo() -> ObjectCountRepo:
    """Create the repository chosen by COUNT_REPO (or the ENV default).

    In: environment variables. Out: ObjectCountRepo.
    """
    return _choose("COUNT_REPO", COUNT_REPOS)()


def get_debug_image_writer() -> Optional[DebugImageWriter]:
    """Create the debug image writer if debug mode is on (DEBUG, or the ENV default).

    In: environment variables. Out: DebugImageWriter, or None when debug mode is off.
    """
    return _choose("DEBUG", DEBUG_MODES)()


def get_count_action() -> CountDetectedObjects:
    """Wire the configured detector, repository and debug mode into the counting use case.

    In: environment variables. Out: CountDetectedObjects.
    """
    return CountDetectedObjects(get_object_detector(), get_count_repo(), get_debug_image_writer())


def get_find_action() -> FindDetectedObjects:
    """Wire the configured detector and debug mode into the predictions use case.

    In: environment variables. Out: FindDetectedObjects.
    """
    return FindDetectedObjects(get_object_detector(), get_debug_image_writer())
