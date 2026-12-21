"""Error raised when a request to Vinted fails before a response is read."""

from dataclasses import dataclass

from ._base import VintedError


@dataclass(eq=False)
class VintedNetworkError(VintedError):
    """Raised when a request fails without a usable HTTP response.

    Wraps every ``httpx.RequestError``: timeouts, connection and protocol
    errors, undecodable response content, and too many redirects. The original
    httpx exception is kept as ``__cause__``.

    Attributes:
        message: Human-readable error message (also ``str(error)``).
        endpoint: The endpoint or URL that was requested.
    """

    endpoint: str
