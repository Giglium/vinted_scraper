"""Error raised for an unexpected Vinted HTTP response."""

from dataclasses import dataclass

import httpx

from ..utils import CF_CHALLENGE, CF_MITIGATED_HEADER, parse_retry_after
from ._base import VintedError


@dataclass(eq=False)
class VintedHTTPError(VintedError):
    """Raised when Vinted answers with an unexpected HTTP response.

    Exposes the response so callers can tell a ``404`` from a ``429`` or a
    ``403`` without parsing the message. Also raised for a ``200`` whose body
    is not valid JSON (e.g. an anti-bot HTML page).

    Attributes:
        message: Human-readable error message (also ``str(error)``).
        endpoint: The endpoint or URL that was requested.
        response: The last ``httpx.Response``, or ``None`` if none was received.
        body: The response body text that was read. For streamed pages (item
            page, landing page) this is only the fragment read before stopping.
    """

    endpoint: str
    response: httpx.Response | None = None
    body: str = ""

    @property
    def status_code(self) -> int | None:
        """HTTP status code, or ``None`` if no response was received."""
        return self.response.status_code if self.response is not None else None

    @property
    def headers(self) -> httpx.Headers:
        """Response headers, empty if no response was received."""
        return self.response.headers if self.response is not None else httpx.Headers()

    @property
    def retry_after(self) -> int | None:
        """Seconds to wait before retrying, from the ``Retry-After`` header.

        Accepts both header forms (delay-seconds and HTTP date). ``None`` when
        the header is missing or invalid; ``0`` when the date is in the past.
        """
        return parse_retry_after(self.headers.get("Retry-After"))

    @property
    def is_challenge(self) -> bool:
        """Whether Cloudflare answered with a bot challenge.

        Cloudflare marks challenge responses with ``cf-mitigated: challenge``.
        A challenge cannot be solved by this library: wait, change IP, or
        supply a session from a real browser.
        """
        value = self.headers.get(CF_MITIGATED_HEADER) or ""
        return value.strip().lower() == CF_CHALLENGE
