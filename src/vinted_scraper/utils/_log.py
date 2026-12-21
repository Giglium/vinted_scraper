# pylint: disable=line-too-long, too-many-arguments
"""Logging utilities for vinted_scraper."""

import logging
from logging import Logger
from typing import Any
from urllib.parse import urlencode

__all__ = [
    "log_constructor",
    "log_cookie_fetch_failed",
    "log_error",
    "log_cookie_retry",
    "log_curl_request",
    "log_curl_response",
    "log_interaction",
    "log_item",
    "log_refresh_cookie",
    "log_search",
    "log_session_fetched",
    "log_sleep",
    "log_user",
]


def log_constructor(
    *,
    log: Logger,
    self: object,
    baseurl: str,
    user_agent: str | None,
    session: object | None,
    config: dict[str, Any] | None,
) -> None:
    """Logs initialization of VintedScraper/VintedWrapper.

    Args:
        log: Logger instance.
        self: The object being initialized.
        baseurl: Base URL being used.
        user_agent: User agent string (truncated in log).
        session: Session identity (logged as 'provided' or 'auto-fetch').
        config: Configuration dictionary.
    """
    log.debug(
        "Initializing %s(baseurl=%s, user_agent=%s, session=%s, config=%s)",
        self.__class__.__name__,
        baseurl,
        (user_agent[:50] + "...") if user_agent else None,
        "provided" if session else "auto-fetch",
        config,
    )


def log_interaction(log: Logger, i: int, retries: int) -> None:
    """Logs cookie fetch retry attempt.

    Args:
        log: Logger instance.
        i: Current attempt number (0-indexed).
        retries: Total number of retries allowed.
    """
    log.debug("Cookie fetch attempt %d/%d", i + 1, retries)


def log_sleep(log: Logger, time: int) -> None:
    """Logs sleep duration between retries.

    Args:
        log: Logger instance.
        time: Sleep duration in seconds.
    """
    log.debug("Sleeping for %d seconds", time)


def log_refresh_cookie(log: Logger) -> None:
    """Logs session cookie refresh action.

    Args:
        log: Logger instance.
    """
    log.debug("Refreshing session cookie")


def log_search(log: Logger, params: dict[str, Any] | None) -> None:
    """Logs search() method call with parameters.

    Args:
        log: Logger instance.
        params: Search parameters dictionary.
    """
    log.debug("Calling search() with params: %s", params)


def log_user(log: Logger, user_id: Any) -> None:
    """Logs get_user() method call with the user id.

    Args:
        log: Logger instance.
        user_id: User identifier.
    """
    log.debug("Calling get_user(user_id=%s)", user_id)


def log_item(log: Logger, item_id: str, fields: list[str] | None) -> None:
    """Logs item() method call with item ID and fields.

    Args:
        log: Logger instance.
        item_id: Item identifier.
        fields: List of ``OgField`` values to extract.
    """
    log.debug("Calling item(item_id=%s, fields=%s)", item_id, fields)


def _build_curl_command(url: str, headers: dict[str, str]) -> str:
    """Builds executable curl command from request details.

    Args:
        url: Full request URL.
        headers: Request headers dictionary.

    Returns:
        Formatted curl command string.
    """
    curl_parts = ["curl"]
    for key, value in headers.items():
        # Escape single quotes in header values
        escaped_value = value.replace("'", "'\\''")
        curl_parts.append(f"-H '{key}: {escaped_value}'")
    curl_parts.append(f"'{url}'")
    return " \\\n  ".join(curl_parts)


def log_curl_request(
    log: Logger,
    base_url: str,
    endpoint: str,
    headers: dict[str, str],
    params: dict[str, Any] | None,
) -> None:
    """Logs detailed HTTP request with reproducible curl command.

    Args:
        log: Logger instance.
        base_url: The chosen client's base URL (site or ``api.`` host).
        endpoint: Relative API endpoint path.
        headers: Request headers.
        params: Query parameters dictionary.
    """
    if not log.isEnabledFor(logging.DEBUG):
        return
    full_url = f"{base_url}{endpoint}"
    if params:
        full_url = f"{full_url}?{urlencode(params)}"

    curl_cmd = _build_curl_command(full_url, headers)
    log.debug("API Request: GET %s with params %s", endpoint, params)
    log.debug("Curl command:\n%s", curl_cmd)


def log_curl_response(
    log: Logger,
    endpoint: str,
    status_code: int,
    headers: Any,
    body: str | None = None,
) -> None:
    """Logs detailed HTTP response with status, headers, and body.

    Args:
        log: Logger instance.
        endpoint: API endpoint that was called.
        status_code: HTTP status code.
        headers: Response headers.
        body: Response body (truncated if over 1000 chars).
    """
    if not log.isEnabledFor(logging.DEBUG):
        return

    log.debug("API Response: %s - Status: %d", endpoint, status_code)
    log.debug("Response Headers: %s", dict(headers))
    if body is not None:
        # Truncate body if too long (over 1000 chars)
        if len(body) > 1000:
            log.debug("Response Body (truncated): %s...", body[:1000])
        else:
            log.debug("Response Body: %s", body)


def log_session_fetched(log: Logger, session: object) -> None:
    """Logs a successful session fetch.

    Args:
        log: Logger instance.
        session: The fetched session (its repr is truncated in the log).
    """
    log.debug("Session fetched successfully: %s...", str(session)[:80])


def log_cookie_retry(log: Logger, status_code: int) -> None:
    """Logs cookie refresh due to 401 Unauthorized.

    Args:
        log: Logger instance.
        status_code: HTTP status code that triggered retry.
    """
    log.debug("Received %d status, refreshing session cookie and retrying", status_code)


def log_cookie_fetch_failed(
    log: Logger, status_code: int | None, attempt: int, retries: int
) -> None:
    """Logs failed cookie fetch attempt.

    Args:
        log: Logger instance.
        status_code: HTTP status code received.
        attempt: Current attempt number (0-indexed).
        retries: Total number of retries allowed.
    """
    log.debug(
        "Cookie fetch failed (attempt %d/%d) with status %s",
        attempt + 1,
        retries,
        status_code or "unknown",
    )


def log_error(log: Logger, message: str) -> None:
    """Logs a library error at ``ERROR`` level.

    Called by ``VintedError`` on creation, so raise sites never log twice.

    Args:
        log: Logger instance.
        message: The error message.
    """
    log.error("%s", message)
