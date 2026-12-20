"""Vinted errors package.

Every error subclasses ``VintedError``, which subclasses ``RuntimeError``.

Classes:
    VintedError: Base class for every vinted_scraper error.
    VintedHTTPError: Unexpected Vinted HTTP response (carries the response).
    VintedNetworkError: Request failed without a response (timeout, connection).
    VintedValidationError: Invalid caller-supplied value (base URL, endpoint).
"""

from ._base import VintedError
from ._http_error import VintedHTTPError
from ._network_error import VintedNetworkError
from ._validation_error import VintedValidationError

__all__ = [
    "VintedError",
    "VintedHTTPError",
    "VintedNetworkError",
    "VintedValidationError",
]
