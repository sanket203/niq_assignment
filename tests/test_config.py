import pytest

from counter import config
from counter.adapters.count_repo import CountInMemoryRepo, CountMongoDBRepo
from counter.adapters.object_detector import FakeObjectDetector, TFSObjectDetector
from counter.domain.actions import CountDetectedObjects

CONFIG_VARIABLES = ["ENV", "OBJECT_DETECTOR", "COUNT_REPO", "TFS_HOST", "TFS_PORT",
                    "MODEL_NAME", "MONGO_HOST", "MONGO_PORT", "MONGO_DB", "POSTGRES_DSN"]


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
