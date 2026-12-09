"""Tests for counter/logs.py, and a guard that the application code never prints."""
import ast
import logging
from pathlib import Path

import pytest

from counter.logs import _StderrHandler, configure_logging

COUNTER_PACKAGE = Path(__file__).parents[1] / "counter"


@pytest.fixture(autouse=True)
def no_log_level(monkeypatch):
    monkeypatch.delenv("LOG_LEVEL", raising=False)


def stderr_handlers():
    return [h for h in logging.getLogger().handlers if isinstance(h, _StderrHandler)]


def test_defaults_to_info():
    configure_logging()

    assert logging.getLogger().level == logging.INFO


@pytest.mark.parametrize("value, level", [("debug", logging.DEBUG), ("WARNING", logging.WARNING)])
def test_level_comes_from_log_level(monkeypatch, value, level):
    monkeypatch.setenv("LOG_LEVEL", value)

    configure_logging()

    assert logging.getLogger().level == level


def test_unknown_level_is_rejected(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "loud")

    with pytest.raises(ValueError, match="Unknown LOG_LEVEL 'LOUD'. Expected one of: DEBUG, INFO, WARNING, ERROR"):
        configure_logging()


def test_calling_twice_adds_one_handler():
    configure_logging()
    configure_logging()

    assert len(stderr_handlers()) == 1


def test_records_go_to_stderr_with_time_level_and_logger(capsys):
    configure_logging()

    logging.getLogger("counter.example").warning("disk %s", "full")

    out, err = capsys.readouterr()
    assert out == ""
    assert err.rstrip().endswith("WARNING counter.example: disk full")
    assert err[:4].isdigit()  # starts with the date


def test_records_below_the_level_are_dropped(capsys, monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    configure_logging()

    logging.getLogger("counter.example").info("hidden")

    assert capsys.readouterr().err == ""


def print_calls(path: Path):
    tree = ast.parse(path.read_text(), filename=str(path))
    return [node.lineno for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print"]


def test_application_code_never_prints():
    """Use logging.getLogger(__name__) instead; the CLI writes its result with sys.stdout.write."""
    offenders = {str(path.relative_to(COUNTER_PACKAGE.parent)): lines
                 for path in sorted(COUNTER_PACKAGE.rglob("*.py")) if (lines := print_calls(path))}

    assert offenders == {}
