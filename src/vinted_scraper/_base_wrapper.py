"""Base Vinted wrapper with shared logic for sync and async variants."""

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, NoReturn

import httpx

from .errors import VintedHTTPError, VintedNetworkError, VintedValidationError
from .models import VintedSession
from .utils import (
    API_CATALOG_ITEMS,
    API_ITEM_PAGE,
    API_USER,
    SESSION_COOKIE_NAME,
    api_base_url,
    format_cookie_header,
    get_cookie_headers,
    get_curl_headers,
    get_httpx_config,
    get_random_user_agent,
    locale_from_base_url,
    log_constructor,
    site_base_url,
    url_validator,
)

_log = logging.getLogger(__name__)

_RELATIVE_ENDPOINT = re.compile(r"/(?!/)(?!.*://)[^\\]*", re.DOTALL)


@dataclass
class BaseVintedWrapper:
    """Shared base for synchronous and asynchronous Vinted API wrappers.

    Contains all non-I/O logic: URL validation, defaults, header building,
    response handling, and retry/cookie logic.

    Attributes:
        baseurl: Vinted domain URL (e.g., "https://www.vinted.com").
        session: The API identity (cookies + CSRF token + anonymous id) as a
            ``VintedSession``. Auto-fetched when None or empty.
        user_agent: Custom user agent string. Auto-generated if None.
        config: httpx client configuration dict.
        cookie_names: List of cookie names to extract.
            Defaults to ["access_token_web"].
        locale: Optional ``Locale`` override (e.g. "en-US" to force USD prices
            off a country host). When None, the locale is read from the landing
            page's ``<html lang>`` tag, falling back to a value guessed from
            ``baseurl``.
    """

    baseurl: str
    session: VintedSession | None = None
    user_agent: str | None = None
    config: dict[str, Any] | None = None
    cookie_names: list[str] | None = None
    locale: str | None = None

    def _needs_session(self) -> bool:
        """Return whether a session must be fetched from the landing page.

        Returns:
            ``True`` when the session is unset or empty.
        """
        return self.session is None or self.session.is_empty()

    def _validate_and_init(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate base URL, set defaults, and return both httpx configs.

        Called by subclass ``__post_init__`` implementations.

        Returns:
            Tuple ``(site_config, api_config)``, each suitable for passing to
            ``httpx.Client`` or ``httpx.AsyncClient``.

        Raises:
            VintedValidationError: If the base URL is invalid.
        """
        if not url_validator(self.baseurl):
            raise VintedValidationError(
                f"'{self.baseurl}' is not a valid url, please check it!",
                self.baseurl,
            )

        log_constructor(
            log=_log,
            self=self,
            baseurl=self.baseurl,
            user_agent=self.user_agent,
            session=self.session,
            config=self.config,
        )

        if self.user_agent is None:
            self.user_agent = get_random_user_agent()
        if self.cookie_names is None:
            self.cookie_names = [SESSION_COOKIE_NAME]

        assert self.cookie_names is not None  # nosec: guaranteed by above

        # Normalize to the www. site form; derive the api. host from it.
        self.baseurl = site_base_url(self.baseurl)
        api_base = api_base_url(self.baseurl)

        return (
            get_httpx_config(self.baseurl, self.config),
            get_httpx_config(api_base, self.config),
        )

    def _locale(self) -> str:
        """Resolve the ``Locale`` value to send with requests.

        Resolution order: the explicit ``locale`` override, then the ``locale``
        read from the current ``session`` (from the landing page), then a guess
        from ``baseurl``. Resolved per call so a session refresh is reflected.

        Returns:
            The ``Locale`` header value (e.g. ``"it-IT"``).
        """
        if self.locale is not None:
            return self.locale
        if self.session is not None and self.session.locale is not None:
            return self.session.locale
        return locale_from_base_url(self.baseurl)

    # -- curl helpers ---------------------------------------------------------

    def _build_curl_headers(self) -> dict[str, str]:
        """Build headers for an API request.

        Returns:
            Header dictionary.
        """
        return get_curl_headers(
            self.baseurl,
            self.user_agent,
            self._locale(),
            self.session,
        )

    def _build_page_headers(self) -> dict[str, str]:
        """Build browser-like headers for an item page (document) request.

        Returns:
            Header dictionary including the session cookie, if available.
        """
        headers = get_cookie_headers(self.baseurl, self.user_agent, self._locale())
        cookies = self.session.cookies if self.session else {}
        cookie_str = format_cookie_header(cookies)
        if cookie_str:
            headers["Cookie"] = cookie_str
        return headers

    @staticmethod
    def _handle_curl_response(
        response: httpx.Response, endpoint: str
    ) -> dict[str, Any]:
        """Process a successful (200) curl response.

        Args:
            response: httpx response object.
            endpoint: The endpoint that was called.

        Returns:
            Parsed JSON dict.

        Raises:
            VintedHTTPError: If the body is not valid JSON (e.g. an HTML
                anti-bot page served with a ``200``) or is not a JSON object.
        """
        try:
            data = response.json()
        except ValueError as e:
            raise VintedHTTPError(
                f"Invalid JSON response from {endpoint}: {e}",
                endpoint,
                response,
                response.text,
            ) from e
        if not isinstance(data, dict):
            raise VintedHTTPError(
                f"Unexpected JSON response from {endpoint}: expected an object, "
                f"got {type(data).__name__}",
                endpoint,
                response,
                response.text,
            )
        return data

    @staticmethod
    def _raise_curl_error(
        endpoint: str, response: httpx.Response, body: str
    ) -> NoReturn:
        """Raise for a non-200/non-401 curl response.

        Args:
            endpoint: The endpoint that was called.
            response: The httpx response received.
            body: The body text already read by the caller (the full body for
                ``curl``, the streamed ``<head>`` fragment for ``item``).

        Raises:
            VintedHTTPError: Always.
        """
        raise VintedHTTPError(
            f"Cannot perform API call to endpoint {endpoint}, "
            f"error code: {response.status_code}",
            endpoint,
            response,
            body,
        )

    @staticmethod
    @contextmanager
    def _request_errors(endpoint: str) -> Iterator[None]:
        """Turn any ``httpx.RequestError`` raised inside into ``VintedNetworkError``.

        Args:
            endpoint: The endpoint or URL being requested.

        Raises:
            VintedNetworkError: If the request fails without a response
                (timeout, connection, decoding or redirect error).
        """
        try:
            yield
        except httpx.RequestError as e:
            raise VintedNetworkError(
                f"Request to {endpoint} failed: {type(e).__name__}: {e}",
                endpoint,
            ) from e

    @staticmethod
    def _validate_endpoint(endpoint: str) -> None:
        """Ensure ``endpoint`` is a relative path that cannot change the host.

        httpx replaces the client ``base_url`` when given an absolute URL or a
        ``//host/path`` reference, which would send the Vinted cookies and
        headers to another host.

        Args:
            endpoint: The endpoint passed to ``curl()``.

        Raises:
            VintedValidationError: If the endpoint is not a relative path
                starting with a single ``/``, or contains ``://`` or a
                backslash.
        """
        if not _RELATIVE_ENDPOINT.fullmatch(endpoint):
            raise VintedValidationError(
                f"'{endpoint}' is not a valid endpoint, "
                "it must be a relative path starting with a single '/'",
                endpoint,
            )

    # -- search / item helpers ------------------------------------------------

    @staticmethod
    def _search_endpoint() -> str:
        """Return the catalog search endpoint (relative path)."""
        return API_CATALOG_ITEMS

    @staticmethod
    def _item_endpoint(item_id: str) -> str:
        """Return the public item page (HTML) endpoint for the given item_id.

        The JSON item endpoint (``/api/v2/items/{id}/details``) is blocked by the
        anti-bot protection and returns ``403`` (see
        https://github.com/Giglium/vinted_scraper/issues/59). This public item
        page is a plain document navigation and is not blocked the same way; the
        item metadata is read from its OpenGraph ``<head>`` tags.

        Args:
            item_id: The unique identifier of the item.
        """
        return API_ITEM_PAGE.format(item_id=item_id)

    @staticmethod
    def _user_endpoint(user_id: Any) -> str:
        """Return the public user profile endpoint (relative path).

        Args:
            user_id: The unique identifier of the user.
        """
        return API_USER.format(user_id=user_id)

    def _get_cookie_headers(self) -> dict[str, str]:
        """Build headers for the cookie-fetch request.

        Returns:
            Dictionary of HTTP headers.
        """
        return get_cookie_headers(self.baseurl, self.user_agent, self._locale())
