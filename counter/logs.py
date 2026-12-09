"""Logging setup shared by the entrypoints (web app and CLI).

Modules log through `logging.getLogger(__name__)` and never print. The entrypoints call
`configure_logging()` once at start-up; it sends every record to stderr in one format, at the
level named by LOG_LEVEL (DEBUG, INFO, WARNING, ERROR; default INFO).

Never log image data, database passwords or full DSNs.
"""
import logging
import os
import sys

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
DEFAULT_LOG_LEVEL = "INFO"
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


class _StderrHandler(logging.StreamHandler):
    """Writes to whatever sys.stderr is when a record is logged, not when the handler was made.

    So pytest's capture and shell redirections set up later still see the log.
    """

    @property
    def stream(self):
        return sys.stderr

    @stream.setter
    def stream(self, value):
        """Ignore the stream StreamHandler.__init__ sets; stderr is always looked up."""


def configure_logging() -> None:
    """Send all log records to stderr at LOG_LEVEL. Safe to call more than once.

    In: environment variable LOG_LEVEL. Out: none; ValueError if LOG_LEVEL is unknown, raised after
    logging is set up at INFO so the caller can still log the error.
    """
    root = logging.getLogger()
    if not any(isinstance(handler, _StderrHandler) for handler in root.handlers):
        handler = _StderrHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        root.addHandler(handler)

    level = os.environ.get("LOG_LEVEL", DEFAULT_LOG_LEVEL).upper()
    if level not in LOG_LEVELS:
        root.setLevel(DEFAULT_LOG_LEVEL)
        raise ValueError(f"Unknown LOG_LEVEL '{level}'. Expected one of: {', '.join(LOG_LEVELS)}")
    root.setLevel(level)
