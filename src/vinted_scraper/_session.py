"""Session-fetch helpers: build a ``VintedSession`` and handle fetch failures.

These are the stateless pieces of the landing-page session fetch, shared by the
sync and async wrappers. They live here (rather than on the wrapper) because
they never touch instance state: they only turn a landing-page response into a
``VintedSession`` and decide what to do when the fetch does not succeed.
"""

import logging
from typing import NoReturn

import httpx

from .errors import VintedHTTPError
from .models import VintedSession
from .utils import (
    HTTP_OK,
    HTTP_TOO_MANY_REQUESTS,
    RETRY_BASE_SLEEP,
    extract_anon_id_from_response,
    extract_cookie_from_response,
    extract_locale_from_html,
    log_cookie_fetch_failed,
    log_session_fetched,
    log_sleep,
)

# NOTE: the CSRF token is intentionally not auto-fetched right now (the API
# accepts calls without it, see ``build_session``). To re-enable, restore the
# ``extract_csrf_token`` import from ``.utils`` and the commented lines below.

__all__ = [
    "build_session",
    "handle_session_failure",
    "raise_session_error",
]

_log = logging.getLogger(__name__)


def build_session(
    response: httpx.Response, html: str, cookie_names: list[str]
) -> VintedSession:
    """Build a ``VintedSession`` from a the landing-page response.

    Bundles the cookies (from the response), the anonymous id (from the
    headers) and the market ``locale`` (from the page's ``<html lang>`` tag). A
    warning is logged for any missing.

    The CSRF token is currently **not** auto-fetched: the API accepts calls
    without it, so parsing it out of ``html`` is skipped.

    Args:
        response: The landing page response.
        html: The HTML head fragment read from the landing page request; parsed
            for the ``<html lang>`` locale (and, if re-enabled, the CSRF token).
        cookie_names: Cookie names to extract.

    Returns:
        The built ``VintedSession``.
    """
    session = VintedSession(
        cookies=extract_cookie_from_response(response, cookie_names),
        # csrf_token=extract_csrf_token(html),  # not currently required by the API
        anon_id=extract_anon_id_from_response(response),
        locale=extract_locale_from_html(html),
    )
    if not session.cookies:
        _log.warning("Session is missing 'cookies'")
    if session.anon_id is None:
        _log.warning("Session is missing 'anon_id'")
    if session.locale is None:
        _log.warning("Could not read 'locale' from the <html lang>")
    log_session_fetched(_log, session)
    return session


def handle_session_failure(
    response: httpx.Response, attempt: int, retries: int
) -> float:
    """Log a failed session attempt and return the sleep duration.

    Args:
        response: httpx response object.
        attempt: Current attempt number (0-indexed).
        retries: Total retry count.

    Returns:
        Seconds to sleep before the next attempt.
    """
    log_cookie_fetch_failed(_log, response.status_code, attempt, retries)
    sleep_time = RETRY_BASE_SLEEP**attempt
    log_sleep(_log, sleep_time)
    return sleep_time


def raise_session_error(
    base_url: str | httpx.URL, response: httpx.Response | None, body: str = ""
) -> NoReturn:
    """Raise after all session-fetch retries are exhausted.

    Args:
        base_url: The base URL that was targeted.
        response: Last httpx response (may be ``None``).
        body: Landing-page fragment read from the last response.

    Raises:
        VintedHTTPError: Always.
    """
    if response is None:
        reason = "no response received"
    elif response.status_code == HTTP_TOO_MANY_REQUESTS:
        retry_after = response.headers.get("Retry-After")
        reason = f"rate limited (status code {HTTP_TOO_MANY_REQUESTS}"
        reason += f", Retry-After: {retry_after})" if retry_after else ")"
    elif response.status_code != HTTP_OK:
        reason = f"status code {response.status_code}, expected {HTTP_OK}"
    else:
        reason = (
            f"status code {HTTP_OK} but the page did not hand over a usable "
            "session (missing cookies or anonymous ID)"
        )
    raise VintedHTTPError(
        f"Cannot fetch session from {base_url}: {reason}.",
        str(base_url),
        response,
        body,
    )
