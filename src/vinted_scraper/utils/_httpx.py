"""HTTP utilities for httpx client configuration, cookie and header handling."""

import math
import time
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from ._constants import ANON_ID_HEADER, DEFAULT_TIMEOUT

__all__ = [
    "extract_anon_id_from_response",
    "extract_cookie_from_response",
    "get_httpx_config",
    "parse_retry_after",
]


def get_httpx_config(
    baseurl: str, config: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Returns configuration dictionary for httpx.Client.

    Provides default configuration (base_url, timeout, follow_redirects)
    and merges with custom config if provided.

    Args:
        baseurl: The base URL for the httpx client.
        config: Optional custom configuration to merge with defaults.

    Returns:
        Dictionary containing httpx client configuration.
    """
    default_config = {
        "base_url": baseurl,
        "timeout": httpx.Timeout(DEFAULT_TIMEOUT),
        "follow_redirects": True,
    }

    return {**default_config, **(config or {})}


def extract_cookie_from_response(
    response: httpx.Response, cookie_names: list[str]
) -> dict[str, str]:
    """Extracts specified cookies from httpx response.

    Args:
        response: The httpx response object.
        cookie_names: List of cookie names to extract.

    Returns:
        Dictionary with cookie names as keys and values.
    """
    return {
        name: response.cookies.get(name)
        for name in cookie_names
        if response.cookies.get(name)
    }


def extract_anon_id_from_response(response: httpx.Response) -> str | None:
    """Extracts the anonymous id header from an httpx response.

    Args:
        response: The httpx response object.

    Returns:
        The trimmed anonymous id, or ``None`` if absent/empty.
    """
    return (response.headers.get(ANON_ID_HEADER) or "").strip() or None


def parse_retry_after(value: str | None) -> int | None:
    """Parse a ``Retry-After`` header value into seconds.

    Args:
        value: Raw header value: delay-seconds (``"30"``) or an HTTP date
            (``"Wed, 21 Oct 2026 07:28:00 GMT"``).

    Returns:
        Seconds to wait (``0`` for a date in the past), or ``None`` when the
        value is missing or cannot be parsed.
    """
    if not value:
        return None
    value = value.strip()
    try:
        if value.isascii() and value.isdecimal():
            return int(value)
        date = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        # ValueError also covers int() past the max str-digits limit.
        return None
    if date.tzinfo is None:  # HTTP asctime dates are implicitly GMT.
        date = date.replace(tzinfo=timezone.utc)
    return max(0, math.ceil(date.timestamp() - time.time()))
