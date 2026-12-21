"""Error raised for an invalid caller-supplied value."""

from dataclasses import dataclass

from ._base import VintedError


@dataclass(eq=False)
class VintedValidationError(VintedError):
    """Raised when a caller-supplied value is rejected before any request.

    Covers an invalid ``baseurl`` passed to a wrapper and an invalid
    ``endpoint`` passed to ``curl()``.

    Attributes:
        message: Human-readable error message (also ``str(error)``).
        value: The rejected value.
    """

    value: str
