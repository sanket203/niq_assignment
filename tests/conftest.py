import logging

import pytest


@pytest.fixture(autouse=True)
def restore_root_logger():
    """configure_logging() changes the root logger; undo it so tests do not affect each other."""
    root = logging.getLogger()
    level, handlers = root.level, list(root.handlers)
    yield
    root.setLevel(level)
    root.handlers[:] = handlers
