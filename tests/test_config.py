from pathlib import Path

import pytest

from counter import config
from counter.adapters.count_repo import CountInMemoryRepo, CountMongoDBRepo
from counter.adapters.debug_image_writer import PillowDebugImageWriter
from counter.adapters.object_detector import FakeObjectDetector, TFSObjectDetector
from counter.domain.actions import CountDetectedObjects

CONFIG_VARIABLES = ["ENV", "OBJECT_DETECTOR", "COUNT_REPO", "DEBUG", "TFS_HOST", "TFS_PORT",
                    "MODEL_NAME", "TFS_TIMEOUT", "MONGO_HOST", "MONGO_PORT", "MONGO_DB", "POSTGRES_DSN"]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for variable in CONFIG_VARIABLES:
        monkeypatch.delenv(variable, raising=False)


def test_defaults_to_dev_adapters():
    assert isinstance(config.get_object_detector(), FakeObjectDetector)
    assert isinstance(config.get_count_repo(), CountInMemoryRepo)


def test_prod_uses_real_adapters(monkeypatch):
    monkeypatch.setenv("ENV", "prod")

    assert isinstance(config.get_object_detector(), TFSObjectDetector)
    assert isinstance(config.get_count_repo(), CountMongoDBRepo)


def test_env_is_case_insensitive(monkeypatch):
    monkeypatch.setenv("ENV", "PROD")

    assert isinstance(config.get_object_detector(), TFSObjectDetector)


def test_adapters_can_be_chosen_independently_of_env(monkeypatch):
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("COUNT_REPO", "memory")

    assert isinstance(config.get_object_detector(), TFSObjectDetector)
    assert isinstance(config.get_count_repo(), CountInMemoryRepo)


def test_tfs_detector_is_built_from_environment(monkeypatch):
    monkeypatch.setenv("OBJECT_DETECTOR", "tfs")
    monkeypatch.setenv("TFS_HOST", "tfserving")
    monkeypatch.setenv("TFS_PORT", "9000")
    monkeypatch.setenv("MODEL_NAME", "my_model")

    assert config.get_object_detector().url == "http://tfserving:9000/v1/models/my_model:predict"


@pytest.mark.parametrize("env", ["staging", "get"])
def test_unknown_env_is_rejected_with_valid_options(monkeypatch, env):
    monkeypatch.setenv("ENV", env)

    with pytest.raises(ValueError, match="Expected one of: dev, prod"):
        config.get_count_action()


def test_unknown_adapter_is_rejected_with_valid_options(monkeypatch):
    monkeypatch.setenv("COUNT_REPO", "cassandra")

    with pytest.raises(ValueError, match="Expected one of: memory, mongo, postgres"):
        config.get_count_repo()


@pytest.mark.parametrize("port_variable, adapter_variable, adapter",
                         [("TFS_PORT", "OBJECT_DETECTOR", "tfs"),
                          ("MONGO_PORT", "COUNT_REPO", "mongo")])
def test_non_numeric_port_fails_at_startup(monkeypatch, port_variable, adapter_variable, adapter):
    monkeypatch.setenv(adapter_variable, adapter)
    monkeypatch.setenv(port_variable, "not-a-port")

    with pytest.raises(ValueError):
        config.get_count_action()


def test_count_action_is_wired_from_chosen_adapters():
    assert isinstance(config.get_count_action(), CountDetectedObjects)


def test_postgres_repo_is_built_from_dsn(monkeypatch):
    built_with = []
    monkeypatch.setattr(config, "CountPostgresRepo", built_with.append)
    monkeypatch.setenv("COUNT_REPO", "postgres")
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://user:secret@db:5432/counter")

    config.get_count_repo()

    assert built_with == ["postgresql://user:secret@db:5432/counter"]


def test_postgres_repo_requires_dsn(monkeypatch):
    monkeypatch.setenv("COUNT_REPO", "postgres")

    with pytest.raises(ValueError, match="requires POSTGRES_DSN"):
        config.get_count_repo()


def test_debug_mode_is_on_by_default_in_dev():
    assert isinstance(config.get_debug_image_writer(), PillowDebugImageWriter)


def test_debug_mode_is_off_by_default_in_prod(monkeypatch):
    monkeypatch.setenv("ENV", "prod")

    assert config.get_debug_image_writer() is None


@pytest.mark.parametrize("value", ["false", "FALSE", "0", "off", "no"])
def test_debug_mode_can_be_turned_off_in_dev(monkeypatch, value):
    monkeypatch.setenv("DEBUG", value)

    assert config.get_debug_image_writer() is None


@pytest.mark.parametrize("value", ["true", "True", "1", "on", "yes"])
def test_debug_mode_can_be_turned_on_in_prod(monkeypatch, value):
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("DEBUG", value)

    assert isinstance(config.get_debug_image_writer(), PillowDebugImageWriter)


def test_unknown_debug_value_is_rejected(monkeypatch):
    monkeypatch.setenv("DEBUG", "maybe")

    with pytest.raises(ValueError, match="Unknown DEBUG 'maybe'"):
        config.get_debug_image_writer()


@pytest.mark.parametrize("debug, writes_images", [("true", True), ("false", False)])
def test_actions_are_wired_with_the_debug_mode(monkeypatch, tmp_path, debug, writes_images):
    """End to end through config: debug mode decides whether tmp/debug/ gets images."""
    image_path = Path(__file__).parent.parent / "resources" / "images" / "cat.jpg"
    monkeypatch.chdir(tmp_path)  # debug images go to ./tmp/debug
    monkeypatch.setenv("DEBUG", debug)

    with open(image_path, "rb") as image:
        config.get_count_action().execute(image, 0.5)
    with open(image_path, "rb") as image:
        config.get_find_action().execute(image, 0.5)

    assert (tmp_path / "tmp" / "debug").exists() == writes_images


def test_tfs_timeout_defaults_to_10_seconds(monkeypatch):
    monkeypatch.setenv("OBJECT_DETECTOR", "tfs")

    assert config.get_object_detector().timeout_seconds == 10.0


def test_tfs_timeout_can_be_set(monkeypatch):
    monkeypatch.setenv("OBJECT_DETECTOR", "tfs")
    monkeypatch.setenv("TFS_TIMEOUT", "2.5")

    assert config.get_object_detector().timeout_seconds == 2.5


@pytest.mark.parametrize("value", ["abc", "0", "-3", "nan"])
def test_invalid_tfs_timeout_is_rejected(monkeypatch, value):
    monkeypatch.setenv("OBJECT_DETECTOR", "tfs")
    monkeypatch.setenv("TFS_TIMEOUT", value)

    with pytest.raises(ValueError, match="TFS_TIMEOUT must be a positive number"):
        config.get_object_detector()


def test_describe_names_the_chosen_adapters(monkeypatch):
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("COUNT_REPO", "Postgres")

    assert config.describe() == "OBJECT_DETECTOR=tfs COUNT_REPO=postgres DEBUG=false"


def test_describe_never_includes_the_dsn(monkeypatch):
    monkeypatch.setenv("COUNT_REPO", "postgres")
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://counter:s3cret@db.internal:5432/counter")

    description = config.describe()

    assert "s3cret" not in description
    assert "db.internal" not in description
