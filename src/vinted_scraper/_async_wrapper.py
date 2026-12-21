# jscpd:ignore-start
# pylint: disable=duplicate-code,too-many-arguments,too-many-positional-arguments
"""Async Vinted wrapper for raw JSON responses."""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

from ._base_wrapper import BaseVintedWrapper
from ._session import build_session, handle_session_failure, raise_session_error
from .models import VintedSession
from .utils import (
    CSRF_MARKER,
    DEFAULT_RETRIES,
    HEAD_END_TAG,
    HTTP_OK,
    HTTP_TOO_MANY_REQUESTS,
    HTTP_UNAUTHORIZED,
    STREAM_CHUNK_SIZE,
    ChunkAccumulator,
    log_cookie_retry,
    log_curl_request,
    log_curl_response,
    log_interaction,
    log_item,
    log_refresh_cookie,
    log_search,
    log_user,
    parse_item_page,
)

_log = logging.getLogger(__name__)


@dataclass
class AsyncVintedWrapper(BaseVintedWrapper):
    """Asynchronous Vinted API wrapper returning raw JSON responses.

    Handles cookie management, retries, and async HTTP requests automatically.
    Returns raw JSON dictionaries instead of typed objects.

    Attributes:
        baseurl: Vinted domain URL (e.g., "https://www.vinted.com").
        session: API identity (VintedSession). Auto-fetched if None or empty.
        user_agent: Custom user agent string. Auto-generated if None.
        config: httpx client configuration dict.
        cookie_names: List of cookie names to extract. Defaults to ["access_token_web"].
        locale: Optional ``Locale`` override (e.g. "en-US"). Read from the
            landing page when None, falling back to a guess from ``baseurl``.

    Example:
        See https://github.com/Giglium/vinted_scraper/blob/main/examples/async_wrapper.py
    """

    _client: httpx.AsyncClient = field(init=False, repr=False)
    _api_client: httpx.AsyncClient = field(init=False, repr=False)
    _refresh_lock: asyncio.Lock = field(init=False, repr=False)

    @classmethod
    async def create(
        cls,
        baseurl: str,
        user_agent: str | None = None,
        config: dict[str, Any] | None = None,
        cookie_names: list[str] | None = None,
        session: VintedSession | None = None,
        locale: str | None = None,
    ):
        """Factory method to create an AsyncVintedWrapper instance.

        Use this instead of direct instantiation to automatically fetch the
        session identity. Pass
        ``session`` to reuse a prefetched one and skip the network fetch.

        Args:
            baseurl: Vinted domain URL (e.g., "https://www.vinted.com").
            user_agent: Custom user agent string. Auto-generated if None.
            config: httpx client configuration dict.
            cookie_names: List of cookie names to extract. Defaults to ["access_token_web"].
            session: A prefetched ``VintedSession``. Auto-fetched if None/empty.
            locale: Optional ``Locale`` override. When None, the locale is read
                from the landing page, falling back to a guess from ``baseurl``.

        Returns:
            Initialized AsyncVintedWrapper instance with a resolved session.
        """
        _log.debug("Creating the async wrapper using the factory method")
        self = cls(
            baseurl,
            session=session,
            user_agent=user_agent,
            config=config,
            cookie_names=cookie_names,
            locale=locale,
        )
        if self._needs_session():
            await self.refresh_session()
        return self

    def __post_init__(self) -> None:
        """Initialize AsyncVintedWrapper after dataclass initialization.

        Validates the base URL, sets up user agent, and initializes the two
        httpx async clients (site host and ``api.`` host).

        Raises:
            VintedValidationError: If the base URL is invalid.

        Note:
            Use the create() factory method instead of direct instantiation to
            automatically fetch the session cookie.
        """
        site_config, api_config = self._validate_and_init()
        self._client = httpx.AsyncClient(**site_config)
        self._api_client = httpx.AsyncClient(**api_config)
        self._refresh_lock = asyncio.Lock()

    async def refresh_session(
        self,
        retries: int = DEFAULT_RETRIES,
        *,
        stale_session: VintedSession | None = None,
    ) -> VintedSession:
        """Manually refresh the session cookie and API tokens.

        Refreshes run one at a time. When ``stale_session`` is given and
        ``self.session`` is no longer that object, another request already
        replaced it: the current session is returned without fetching.

        Args:
            retries: Number of retry attempts (default: 3).
            stale_session: The session a failed request was sent with. Leave
                None to always refresh.

        Returns:
            The current ``VintedSession``.

        Raises:
            VintedHTTPError: If the session cannot be fetched after all retries.
            VintedNetworkError: If the request fails without a response.
        """
        async with self._refresh_lock:
            if (
                stale_session is not None
                and self.session is not None
                and self.session is not stale_session
            ):
                return self.session
            log_refresh_cookie(_log)
            session = await AsyncVintedWrapper.fetch_session(
                self._client,
                self._get_cookie_headers(),
                self.cookie_names,
                retries,
            )
            self.session = session
            return session

    @staticmethod
    async def fetch_session(
        client: httpx.AsyncClient,
        headers: dict[str, str],
        cookie_names: list[str],
        retries: int = DEFAULT_RETRIES,
    ) -> VintedSession:
        """Fetch the full session identity from Vinted's landing page (async).

        Args:
            client: httpx.AsyncClient instance.
            headers: HTTP headers dictionary.
            cookie_names: List of cookie names to extract.
            retries: Number of retry attempts (default: 3).

        Returns:
            A ``VintedSession`` with the cookies, CSRF token and anonymous id.

        Raises:
            VintedHTTPError: If the session cannot be fetched after all retries,
                or at once on a ``429`` (rate limited).
            VintedNetworkError: If the request fails without a response.
        """
        response, html = None, ""

        for i in range(retries):
            log_interaction(_log, i, retries)
            html, response = await AsyncVintedWrapper._stream_until(
                client, "/", headers, CSRF_MARKER
            )

            if response.status_code == HTTP_OK:
                session = build_session(response, html, cookie_names)
                if session.is_usable():
                    return session

            if response.status_code == HTTP_TOO_MANY_REQUESTS:
                break  # Retrying a rate limit only extends it.

            sleep_time = handle_session_failure(response, i, retries)
            if i < retries - 1:
                await asyncio.sleep(sleep_time)

        raise_session_error(client.base_url, response, html)

    @staticmethod
    async def _stream_until(
        client: httpx.AsyncClient, url: str, headers: dict[str, str], stop_marker: str
    ) -> tuple[str, httpx.Response]:
        """Stream ``url``, reading only up to ``stop_marker``.

        Shared by :meth:`item` (stops at ``</head>``) and the session fetch
        (stops at the CSRF marker) so that neither downloads the full page body.
        The chunk-boundary bookkeeping lives in :class:`ChunkAccumulator`.

        Args:
            client: httpx.AsyncClient instance.
            url: The URL or endpoint path to request.
            headers: Request headers for the GET.
            stop_marker: The text marker that ends the read.

        Returns:
            Tuple of ``(html, response)``. ``html`` is empty for non-200
            responses.

        Raises:
            VintedNetworkError: If the request fails without a response.
        """
        acc = ChunkAccumulator(stop_marker)
        with AsyncVintedWrapper._request_errors(url):
            async with client.stream("GET", url, headers=headers) as response:
                if response.status_code == HTTP_OK:
                    async for chunk in response.aiter_text(
                        chunk_size=STREAM_CHUNK_SIZE
                    ):
                        if acc.add(chunk):
                            break
                else:
                    await response.aread()
        return acc.text, response

    async def search(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Search for items on Vinted asynchronously.

        Args:
            params: Query parameters. Common parameters:
                - search_text: Search query
                - page: Page number
                - per_page: Items per page
                - price_from: Minimum price
                - price_to: Maximum price
                - order: Sort order
                - attribute_ids[catalog]: Category IDs (comma-separated;
                - attribute_ids[status]: Condition IDs (comma-separated;
                - attribute_ids[brand]: Brand IDs (comma-separated;
                - attribute_ids[size]: Size IDs (comma-separated;

        Returns:
            Dictionary containing JSON response with search results.
        """
        log_search(_log, params)
        return await self.curl(
            self._search_endpoint(), params=params, api_endpoint=True
        )

    async def get_user(self, user_id: int | str) -> dict[str, Any]:
        """Read a user's profile.

        Args:
            user_id: The unique identifier of the user.

        Returns:
            Dictionary containing JSON response of the user.
        """
        log_user(_log, user_id)
        return await self.curl(self._user_endpoint(user_id), api_endpoint=False)

    async def item(
        self, item_id: str, fields: list[str] | None = None
    ) -> dict[str, Any]:
        """Read item metadata from the public item page (HTML), asynchronously.

        The JSON item endpoint (``/api/v2/items/{id}/details``) is blocked by the
        anti-bot protection and returns ``403`` (see
        https://github.com/Giglium/vinted_scraper/issues/59), so the item data is
        read from the public item page instead. Uses HTTP streaming to download
        only the ``<head>`` section, extracting OpenGraph meta tags without
        fetching the full page body.

        Args:
            item_id: The unique identifier of the item.
            fields: List of ``OgField`` values to extract. Defaults to all
                fields (``[OgField.TITLE, OgField.DESCRIPTION, OgField.URL,
                OgField.IMAGE]``).

        Returns:
            A dict always containing ``id``, plus keys ``title``,
            ``description``, ``url``, and ``image`` (each present only if
            found and requested).

        Raises:
            VintedHTTPError: If the item page cannot be fetched (non-200 status).
            VintedNetworkError: If the request fails without a response.
        """
        log_item(_log, item_id, fields)
        endpoint = self._item_endpoint(item_id)
        headers = self._build_page_headers()

        head_html, response = await AsyncVintedWrapper._stream_until(
            self._client, endpoint, headers, HEAD_END_TAG
        )
        status_code = response.status_code

        log_curl_response(_log, endpoint, status_code, response.headers, head_html)

        if status_code == HTTP_OK:
            return parse_item_page(item_id, head_html, fields)

        self._raise_curl_error(endpoint, response, head_html)

    async def curl(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        *,
        api_endpoint: bool = False,
        _retries: int = 0,
    ) -> dict[str, Any]:
        """Send an async HTTP GET request to a relative Vinted API endpoint.

        The ``endpoint`` is always relative and is concatenated with the chosen
        client's ``base_url``: the ``api.`` host when ``api_endpoint`` is True,
        otherwise the site (``www.``) host. Automatically handles headers,
        cookies, retries, and error responses.

        Args:
            endpoint: Relative API endpoint path (e.g., "/api/v2/users/name").
            params: Optional query parameters.
            api_endpoint: Route the request to the ``api.`` host instead of the
                site host.

        Returns:
            Dictionary containing the parsed JSON response.

        Raises:
            VintedHTTPError: If the response status is not 200 or JSON parsing
                fails.
            VintedNetworkError: If the request fails without a response.
        """
        self._validate_endpoint(endpoint)
        client = self._api_client if api_endpoint else self._client
        stale_session = self.session
        headers = self._build_curl_headers()
        log_curl_request(_log, str(client.base_url), endpoint, headers, params)

        with self._request_errors(endpoint):
            response = await client.get(endpoint, headers=headers, params=params)

        log_curl_response(
            _log, endpoint, response.status_code, response.headers, response.text
        )

        if response.status_code == HTTP_OK:
            return self._handle_curl_response(response, endpoint)

        if response.status_code == HTTP_UNAUTHORIZED and _retries < DEFAULT_RETRIES:
            log_cookie_retry(_log, response.status_code)
            await self.refresh_session(stale_session=stale_session)
            return await self.curl(
                endpoint, params, api_endpoint=api_endpoint, _retries=_retries + 1
            )

        self._raise_curl_error(endpoint, response, response.text)

    async def __aenter__(self) -> "AsyncVintedWrapper":  # pragma: no cover
        """Enter async context manager.

        Returns:
            Self for use in async with statement.
        """
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:  # pragma: no cover
        """Exit async context manager and close both HTTP clients.

        Args:
            exc_type: Exception type (unused).
            exc_val: Exception value (unused).
            exc_tb: Exception traceback (unused).
        """
        await self._client.aclose()
        await self._api_client.aclose()

    def __del__(self) -> None:  # pragma: no cover
        """Best-effort cleanup of the HTTP clients on garbage collection.

        Prefer using the async context manager (``async with`` statement)
        for deterministic resource cleanup.

        Note: httpx.AsyncClient exposes ``aclose()`` (async) but not
        ``close()`` (sync). Since ``__del__`` cannot await, we attempt a
        synchronous close via the underlying transport if available.
        """
        for attr in ("_client", "_api_client"):
            client = getattr(self, attr, None)
            if client is None or client.is_closed:
                continue
            try:
                # httpx >=0.28 removed the sync close() helper on AsyncClient
                client.close()  # type: ignore[attr-defined]
            except AttributeError:
                # Fallback: close the underlying transport directly
                transport = getattr(client, "_transport", None)
                if transport is not None and hasattr(transport, "close"):
                    transport.close()


# jscpd:ignore-end
