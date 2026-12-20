"""Base exception for vinted_scraper."""

import logging
from dataclasses import dataclass

from ..utils import log_error

_log = logging.getLogger(__name__)


@dataclass(eq=False)
class VintedError(RuntimeError):
    """Base class for every error raised by vinted_scraper.

    Subclasses ``RuntimeError`` so existing ``except RuntimeError`` code keeps
    working. Catch ``VintedError`` to handle any library error, or one of its
    subclasses for a specific failure.

    The error logs its own message at ``ERROR`` level when created, so raise
    sites do not need a separate log call.

    ``eq=False`` keeps the identity-based equality and hashing of exceptions.

    Attributes:
        message: Human-readable error message (also ``str(error)``).
    """

    message: str

    def __post_init__(self) -> None:
        """Set the exception args and log the error."""
        # Explicit base call: zero-arg super() is unreliable in dataclasses.
        RuntimeError.__init__(self, self.message)
        log_error(_log, self.message)
