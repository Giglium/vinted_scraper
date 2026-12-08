"""HTTP utilities for httpx client configuration and cookie handling."""

from typing import Any

import httpx

from ._constants import ANON_ID_HEADER, DEFAULT_TIMEOUT

__all__ = [
    "get_httpx_config",
    "extract_cookie_from_response",
    "extract_anon_id_from_response",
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
