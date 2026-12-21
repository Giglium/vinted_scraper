# jscpd:ignore-start
# pylint: disable=protected-access,duplicate-code
"""
Test the Async Vinted Wrapper class
"""

import asyncio
import logging
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from src.vinted_scraper import AsyncVintedScraper, AsyncVintedWrapper
from src.vinted_scraper.errors import (
    VintedHTTPError,
    VintedNetworkError,
    VintedValidationError,
)
from src.vinted_scraper.models import VintedItem, VintedJsonModel, VintedSession
from src.vinted_scraper.utils import SESSION_COOKIE_NAME
from tests.utils import (
    BASE_URL,
    COOKIE_VALUE,
    USER_AGENT,
    ClientPatchMixin,
    create_mock,
    make_session,
    read_html_from_file,
    setup_async_mock_cookie_stream,
    setup_async_mock_get,
    setup_async_mock_stream,
    setup_two_clients,
)


class TestAsyncVintedWrapper(ClientPatchMixin, unittest.IsolatedAsyncioTestCase):
    """
    Test the Async Vinted Wrapper class with a Mock for the API call
    """

    client_target = "src.vinted_scraper._async_wrapper.httpx.AsyncClient"

    def test_constructor(self):
        """
        Ensure that the constructor:
         - correctly sets the session cookie and user agent
         - raises an error if the base URL is not valid
         - logs the correct error message
        """
        session = make_session()
        wrapper = AsyncVintedWrapper(BASE_URL, session, USER_AGENT)
        # baseurl is normalized to its www. site form
        self.assertEqual(wrapper.baseurl, "https://www.fakeurl.com")
        self.assertEqual(wrapper.session, session)
        self.assertEqual(wrapper.user_agent, USER_AGENT)

        with self.assertLogs(level=logging.INFO) as cm:
            wrong_url = "wrong url"
            with self.assertRaises(VintedValidationError) as ctx:
                AsyncVintedWrapper(wrong_url)
            self.assertEqual(ctx.exception.value, wrong_url)

            prefix = "ERROR:src.vinted_scraper.errors._base:"
            message = f"'{wrong_url}' is not a valid url, please check it!"
            self.assertEqual(cm.output, [prefix + message])

    async def test_factory_create(self):
        """
        Test the factory `create` method of `AsyncVintedWrapper`.

        This method ensures that the factory method `create`:
        - Successfully creates an instance of `AsyncVintedWrapper`.
        - Properly sets the session cookie if not provided.
        - Makes a single GET request to fetch the session cookie.
        - Correctly sets the user agent
        """
        setup_async_mock_cookie_stream(self.mock_client)

        wrapper = await AsyncVintedWrapper.create(BASE_URL)

        self.assertIsInstance(wrapper, AsyncVintedWrapper)
        self.assertEqual(wrapper.session.cookies, {SESSION_COOKIE_NAME: COOKIE_VALUE})
        self.assertIsNotNone(wrapper.user_agent)
        self.assertEqual(self.mock_client.return_value.stream.call_count, 1)

        wrapper = await AsyncVintedWrapper.create(BASE_URL, user_agent=USER_AGENT)
        self.assertEqual(wrapper.user_agent, USER_AGENT)

    async def test_factory_create_with_session_skips_fetch(self):
        """create() with a provided session does not fetch a new one."""
        setup_async_mock_cookie_stream(self.mock_client)
        session = make_session(csrf_token="x", anon_id="y")

        wrapper = await AsyncVintedWrapper.create(BASE_URL, session=session)

        self.assertIs(wrapper.session, session)
        self.mock_client.return_value.stream.assert_not_called()

    async def test_search(self):
        """Test search method"""
        setup_async_mock_get(self.mock_client, {"items": []})

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        result = await wrapper.search({"search_text": "test"})
        self.assertEqual(result, {"items": []})
        self.mock_client.return_value.get.assert_called_once()

    async def test_search_uses_api_client_with_tokens(self):
        """search() routes to the api. client and forwards the tokens."""
        site, api = setup_two_clients(self.mock_client, {"items": []}, is_async=True)

        wrapper = AsyncVintedWrapper(
            "https://www.fakeurl.com",
            make_session(csrf_token="the-csrf", anon_id="the-anon"),
        )
        await wrapper.search({"search_text": "test"})

        api.get.assert_awaited_once()
        site.get.assert_not_awaited()
        args, kwargs = api.get.call_args
        self.assertEqual(args[0], "/svc-catalogue/items")
        self.assertEqual(kwargs["headers"]["X-Csrf-Token"], "the-csrf")
        self.assertEqual(kwargs["headers"]["X-Anon-Id"], "the-anon")

    async def test_item(self):
        """item reads metadata from the public item page head."""
        setup_async_mock_stream(
            self.mock_client, text=read_html_from_file("item_page_dummy")
        )

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        result = await wrapper.item("123")

        self.assertEqual(result["title"], "A game")
        self.assertIn("Jumbling tower game.", result["description"])
        self.assertEqual(result["url"], "https://www.fakeurl.com/item/item_id")
        self.assertEqual(result["image"], "https://www.fakeurl.com/a.jpg")
        self.assertIn("/items/123", str(self.mock_client.return_value.stream.call_args))

    async def test_item_raises_on_error(self):
        """item raises RuntimeError when the page cannot be fetched."""
        setup_async_mock_stream(self.mock_client, status_code=403, text="")

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with self.assertRaises(RuntimeError):
            await wrapper.item("123")

    async def test_curl_401_retry(self):
        """Test curl method with 401 response triggers cookie refresh"""
        self.mock_client.return_value.get = AsyncMock(
            side_effect=[
                create_mock(status_code=401, text=""),
                create_mock({"success": True}),
            ]
        )
        setup_async_mock_cookie_stream(self.mock_client)

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        result = await wrapper.curl("/test")
        self.assertEqual(result, {"success": True})
        self.assertEqual(self.mock_client.return_value.get.call_count, 2)
        self.assertEqual(self.mock_client.return_value.stream.call_count, 1)

    async def test_curl_error(self):
        """Test curl method with non-200/401 response"""
        setup_async_mock_get(self.mock_client, status_code=500, text="")

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with self.assertRaises(RuntimeError) as ctx:
            await wrapper.curl("/test")
        self.assertIn("500", str(ctx.exception))
        self.assertIsInstance(ctx.exception, RuntimeError)

    async def test_curl_network_error(self):
        """A transport failure in curl becomes VintedNetworkError."""
        cause = httpx.ConnectTimeout("timed out")
        self.mock_client.return_value.get = AsyncMock(side_effect=cause)
        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(VintedNetworkError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            await wrapper.curl("/test")
        self.assertIs(ctx.exception.__cause__, cause)
        self.assertEqual(ctx.exception.endpoint, "/test")

    async def test_item_network_error(self):
        """A transport failure while streaming a page becomes VintedNetworkError."""
        self.mock_client.return_value.stream.side_effect = httpx.ReadTimeout("slow")
        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(VintedNetworkError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            await wrapper.item("123")
        self.assertIsInstance(ctx.exception.__cause__, httpx.ReadTimeout)

    async def test_curl_json_not_an_object(self):
        """Valid JSON that is not an object is rejected, keeping the dict contract."""
        setup_async_mock_get(self.mock_client, json_data=[1, 2], text="[1, 2]")
        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(VintedHTTPError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            await wrapper.curl("/test")
        self.assertIn("expected an object, got list", str(ctx.exception))

    async def test_curl_invalid_json(self):
        """Test curl method with invalid JSON response"""
        setup_async_mock_get(self.mock_client, text="invalid")
        self.mock_client.return_value.get.return_value.json.side_effect = ValueError(
            "Invalid JSON"
        )

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(RuntimeError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            await wrapper.curl("/test")
        self.assertIn("JSON", str(ctx.exception))
        self.assertIsInstance(ctx.exception, VintedHTTPError)
        self.assertEqual(ctx.exception.body, "invalid")

    async def test_refresh_session_no_cookie_in_response(self):
        """A 200 without a cookie is unusable: it warns and then raises."""
        setup_async_mock_cookie_stream(self.mock_client, with_cookie=False)
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with (
            self.assertLogs(level=logging.WARNING) as cm,
            self.assertRaises(RuntimeError),
        ):
            await wrapper.refresh_session(retries=1)
        self.assertTrue(any("cookies" in line for line in cm.output))

    async def test_refresh_session_non_200_status(self):
        """refresh_session raises on a non-200 landing-page status."""
        setup_async_mock_cookie_stream(
            self.mock_client, status_code=500, with_cookie=False
        )
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(RuntimeError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            await wrapper.refresh_session(retries=1)
        self.assertIn("500", str(ctx.exception))
        self.assertIsInstance(ctx.exception, RuntimeError)

    @patch("src.vinted_scraper._async_wrapper.asyncio.sleep", new_callable=AsyncMock)
    async def test_refresh_session_retries_with_sleep(self, mock_sleep):
        """refresh_session sleeps between retries on non-200 responses."""
        setup_async_mock_cookie_stream(
            self.mock_client, status_code=500, with_cookie=False
        )
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with self.assertRaises(RuntimeError), self.assertLogs(level=logging.ERROR):
            await wrapper.refresh_session(retries=2)
        mock_sleep.assert_called_once()

    @patch("src.vinted_scraper._async_wrapper.asyncio.sleep", new_callable=AsyncMock)
    async def test_refresh_session_429_does_not_retry(self, mock_sleep):
        """A landing-page 429 raises at once: no retry, no sleep."""
        setup_async_mock_cookie_stream(
            self.mock_client,
            status_code=429,
            with_cookie=False,
            headers={"Retry-After": "30"},
        )
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(VintedHTTPError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            await wrapper.refresh_session(retries=3)
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(ctx.exception.retry_after, 30)
        self.assertEqual(self.mock_client.return_value.stream.call_count, 1)
        mock_sleep.assert_not_called()

    async def test_fetch_session_returns_all_identifiers(self):
        """fetch_session returns cookies and anon id (CSRF is not auto-fetched)."""
        setup_async_mock_cookie_stream(
            self.mock_client, headers={"X-Anon-Id": "anon-42"}
        )
        self.mock_client.return_value.base_url = BASE_URL

        session = await AsyncVintedWrapper.fetch_session(
            self.mock_client.return_value, {}, [SESSION_COOKIE_NAME]
        )
        self.assertEqual(session.cookies, {SESSION_COOKIE_NAME: COOKIE_VALUE})
        self.assertEqual(session.anon_id, "anon-42")
        # The CSRF token is intentionally not parsed from the landing page.
        self.assertIsNone(session.csrf_token)

    async def test_fetch_session_without_cookie_raises(self):
        """A 200 without a cookie is unusable, so fetch_session raises."""
        setup_async_mock_cookie_stream(self.mock_client, with_cookie=False)
        self.mock_client.return_value.base_url = BASE_URL

        with (
            self.assertLogs(level=logging.WARNING),
            self.assertRaises(RuntimeError),
        ):
            await AsyncVintedWrapper.fetch_session(
                self.mock_client.return_value, {}, [SESSION_COOKIE_NAME], retries=1
            )

    async def test_refresh_session_stores_tokens_and_returns_session(self):
        """refresh_session stores the cookies + anon id and returns the session."""
        setup_async_mock_cookie_stream(
            self.mock_client, headers={"X-Anon-Id": "anon-42"}
        )
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        session = await wrapper.refresh_session()

        self.assertEqual(wrapper.session.anon_id, "anon-42")
        self.assertEqual(session.anon_id, "anon-42")
        self.assertIsNone(session.csrf_token)
        self.assertEqual(session.cookies, {SESSION_COOKIE_NAME: COOKIE_VALUE})
        self.assertEqual(wrapper.session.cookies, {SESSION_COOKIE_NAME: COOKIE_VALUE})


class TestAsyncVintedScraper(ClientPatchMixin, unittest.IsolatedAsyncioTestCase):
    """Test AsyncVintedScraper class"""

    client_target = "src.vinted_scraper._async_wrapper.httpx.AsyncClient"

    async def test_search_returns_vinted_items(self):
        """Test search method returns VintedItem objects"""
        setup_async_mock_get(self.mock_client, {"items": [{"id": 1, "title": "Test"}]})

        scraper = AsyncVintedScraper(BASE_URL, make_session())
        result = await scraper.search({"search_text": "test"})
        self.assertIsInstance(result, list)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].id, 1)
        self.assertEqual(result[0].title, "Test")

    async def test_item_returns_vinted_item(self):
        """Test item method returns VintedItem object"""
        setup_async_mock_stream(
            self.mock_client, text=read_html_from_file("item_page_dummy")
        )

        scraper = AsyncVintedScraper(BASE_URL, make_session())
        result = await scraper.item("123")
        self.assertEqual(result.title, "A game")
        self.assertIn("Jumbling tower game.", result.description)
        self.mock_client.return_value.stream.assert_called_once()

    async def test_curl_returns_vinted_base(self):
        """Test curl method returns VintedJsonModel object"""
        setup_async_mock_get(self.mock_client, {"data": "test", "value": 42})

        scraper = AsyncVintedScraper(BASE_URL, make_session())
        result = await scraper.curl("/test/endpoint")
        self.assertIsInstance(result, VintedJsonModel)
        self.assertEqual(result.json_data["data"], "test")
        self.assertEqual(result.json_data["value"], 42)
        self.mock_client.return_value.get.assert_called_once()

    async def test_enrich_populates_description(self):
        """Test enrich method fetches description and populates item."""
        html = '<meta property="og:description" content="Nice shoes - size 42 leather">'
        setup_async_mock_stream(self.mock_client, text=html)

        scraper = AsyncVintedScraper(BASE_URL, make_session())
        item = VintedItem(json_data={"id": 456, "title": "Nice shoes"})
        result = await scraper.enrich(item)

        self.assertIs(result, item)
        self.assertEqual(result.description, "size 42 leather")

    async def test_enrich_no_description_found(self):
        """Test enrich does not set description when og:description is missing."""
        html = "<html><head></head><body></body></html>"
        setup_async_mock_stream(self.mock_client, text=html)

        scraper = AsyncVintedScraper(BASE_URL, make_session())
        item = VintedItem(json_data={"id": 789, "title": "Some item"})
        result = await scraper.enrich(item)

        self.assertIs(result, item)
        self.assertIsNone(result.description)


class TestAsyncVintedWrapperEdgeCases(
    ClientPatchMixin, unittest.IsolatedAsyncioTestCase
):
    """Test async edge cases and error scenarios"""

    client_target = "src.vinted_scraper._async_wrapper.httpx.AsyncClient"

    async def test_search_with_empty_params(self):
        """Test search with empty parameters"""
        setup_async_mock_get(self.mock_client, {"items": []})

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        result = await wrapper.search({})
        self.assertEqual(result, {"items": []})

    async def test_search_with_none_params(self):
        """Test search with None parameters"""
        setup_async_mock_get(self.mock_client, {"items": []})

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        result = await wrapper.search(None)
        self.assertEqual(result, {"items": []})

    async def test_curl_rejects_non_relative_endpoints(self):
        """curl must not send requests to another host"""
        setup_async_mock_get(self.mock_client, {"success": True})
        wrapper = AsyncVintedWrapper(BASE_URL, make_session())

        for endpoint in (
            "https://evil.com",
            "//evil.com",
            "evil.com",
            "/a\\b",
            "/a://b",
        ):
            with self.subTest(endpoint=endpoint):
                with (
                    self.assertRaises(VintedValidationError) as ctx,
                    self.assertLogs(level=logging.ERROR),
                ):
                    await wrapper.curl(endpoint)
                self.assertIn("is not a valid endpoint", str(ctx.exception))
                self.assertIn(endpoint, str(ctx.exception))
                self.assertEqual(ctx.exception.value, endpoint)

        self.mock_client.return_value.get.assert_not_called()

    async def test_curl_accepts_relative_endpoint(self):
        """A plain relative path is accepted"""
        setup_async_mock_get(self.mock_client, {"success": True})

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        self.assertEqual(await wrapper.curl("/ok/path"), {"success": True})

    async def test_multiple_401_retries_then_success(self):
        """Test multiple 401 responses before success"""
        self.mock_client.return_value.get = AsyncMock(
            side_effect=[
                create_mock(status_code=401, text=""),
                create_mock(status_code=401, text=""),
                create_mock({"success": True}),
            ]
        )
        setup_async_mock_cookie_stream(self.mock_client)

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        result = await wrapper.curl("/test")
        self.assertEqual(result, {"success": True})
        self.assertEqual(self.mock_client.return_value.get.call_count, 3)
        self.assertEqual(self.mock_client.return_value.stream.call_count, 2)

    async def test_401_retry_exhaustion(self):
        """Test that curl raises after DEFAULT_RETRIES consecutive 401s"""
        self.mock_client.return_value.get = AsyncMock(
            return_value=create_mock(status_code=401, text="")
        )
        setup_async_mock_cookie_stream(self.mock_client)

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        with self.assertRaises(RuntimeError) as ctx:
            await wrapper.curl("/test")
        self.assertIn("401", str(ctx.exception))

    async def test_scraper_with_empty_items_list(self):
        """Test AsyncVintedScraper with empty items list"""
        setup_async_mock_get(self.mock_client, {"items": []})

        scraper = AsyncVintedScraper(BASE_URL, make_session())
        result = await scraper.search({"search_text": "nonexistent"})
        self.assertIsInstance(result, list)
        self.assertEqual(len(result), 0)

    async def test_scraper_with_malformed_item_data(self):
        """Test AsyncVintedScraper handles malformed item data gracefully"""
        setup_async_mock_get(
            self.mock_client,
            {
                "items": [
                    {"id": 1},
                    {"title": "Test"},
                    {},
                ]
            },
        )

        scraper = AsyncVintedScraper(BASE_URL, make_session())
        result = await scraper.search({"search_text": "test"})
        self.assertIsInstance(result, list)
        self.assertEqual(len(result), 3)

    async def test_item_head_tag_split_across_chunks(self):
        """item() detects </head> even when it spans two async chunks."""
        html = read_html_from_file("item_page_dummy")
        # Split so "</head>" is broken across boundaries: "</he" | "ad>..."
        split_idx = html.lower().index("</head>") + 4  # after "</he"
        chunk1 = html[:split_idx]
        chunk2 = html[split_idx:]
        setup_async_mock_stream(self.mock_client, chunks=[chunk1, chunk2])

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        result = await wrapper.item("123")

        self.assertEqual(result["title"], "A game")
        self.assertIn("Jumbling tower game.", result["description"])

    async def test_item_head_tag_split_single_char_boundary(self):
        """item() detects </head> split at each possible single-char boundary."""
        html = read_html_from_file("item_page_dummy")
        head_idx = html.lower().index("</head>")

        # Split right after "<" — the rest "/head>..." is in chunk2
        chunk1 = html[: head_idx + 1]
        chunk2 = html[head_idx + 1 :]
        setup_async_mock_stream(self.mock_client, chunks=[chunk1, chunk2])

        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        result = await wrapper.item("123")

        self.assertEqual(result["title"], "A game")


if __name__ == "__main__":
    unittest.main()
# jscpd:ignore-end


class TestAsyncVintedWrapperConcurrent401(
    ClientPatchMixin, unittest.IsolatedAsyncioTestCase
):
    """Concurrent 401s must trigger a single session refresh"""

    client_target = "src.vinted_scraper._async_wrapper.httpx.AsyncClient"

    async def test_concurrent_401_refreshes_once(self):
        """N tasks failing with the same stale session fetch one new session"""
        workers = 5
        failed = 0
        all_failed = asyncio.Event()
        fresh = VintedSession(cookies={SESSION_COOKIE_NAME: "fresh"}, anon_id="new")

        async def fake_get(*_args, headers=None, **_kwargs):
            nonlocal failed
            if COOKIE_VALUE in str(headers):
                failed += 1
                if failed == workers:
                    all_failed.set()
                await all_failed.wait()  # every task sees the 401 first
                return create_mock(status_code=401, text="")
            return create_mock({"success": True})

        self.mock_client.return_value.get = AsyncMock(side_effect=fake_get)
        wrapper = AsyncVintedWrapper(BASE_URL, make_session())

        async def slow_fetch(*_args, **_kwargs):
            await asyncio.sleep(0.05)  # keep the refresh in flight
            return fresh

        with patch.object(
            AsyncVintedWrapper, "fetch_session", new=AsyncMock(side_effect=slow_fetch)
        ) as fetch:
            results = await asyncio.gather(
                *(wrapper.curl("/test") for _ in range(workers))
            )

        self.assertEqual(results, [{"success": True}] * workers)
        self.assertEqual(fetch.await_count, 1)
        self.assertIs(wrapper.session, fresh)

    async def test_explicit_refresh_always_fetches(self):
        """refresh_session() without stale_session keeps refreshing every call"""
        fresh = VintedSession(cookies={SESSION_COOKIE_NAME: "fresh"}, anon_id="new")
        wrapper = AsyncVintedWrapper(BASE_URL, make_session())

        with patch.object(
            AsyncVintedWrapper, "fetch_session", new=AsyncMock(return_value=fresh)
        ) as fetch:
            await wrapper.refresh_session()
            await wrapper.refresh_session()

        self.assertEqual(fetch.await_count, 2)

    async def test_stale_session_already_replaced_skips_fetch(self):
        """A stale session that was already replaced returns the current one"""
        old = make_session()
        wrapper = AsyncVintedWrapper(BASE_URL, old)
        newer = VintedSession(cookies={SESSION_COOKIE_NAME: "newer"}, anon_id="n")
        wrapper.session = newer

        with patch.object(
            AsyncVintedWrapper, "fetch_session", new=AsyncMock()
        ) as fetch:
            result = await wrapper.refresh_session(stale_session=old)

        fetch.assert_not_awaited()
        self.assertIs(result, newer)
        self.assertIs(wrapper.session, newer)

    async def test_stale_session_still_current_fetches(self):
        """A stale session that is still the current one is refreshed"""
        old = make_session()
        wrapper = AsyncVintedWrapper(BASE_URL, old)
        fresh = VintedSession(cookies={SESSION_COOKIE_NAME: "fresh"}, anon_id="f")

        with patch.object(
            AsyncVintedWrapper, "fetch_session", new=AsyncMock(return_value=fresh)
        ) as fetch:
            result = await wrapper.refresh_session(stale_session=old)

        fetch.assert_awaited_once()
        self.assertIs(result, fresh)
        self.assertIs(wrapper.session, fresh)

    async def test_refreshes_never_overlap(self):
        """Concurrent explicit refreshes run one at a time"""
        workers = 5
        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        state = {"active": 0, "peak": 0}

        async def fetch(*_args, **_kwargs):
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
            await asyncio.sleep(0.02)
            state["active"] -= 1
            return make_session()

        with patch.object(
            AsyncVintedWrapper, "fetch_session", new=AsyncMock(side_effect=fetch)
        ):
            await asyncio.gather(*(wrapper.refresh_session() for _ in range(workers)))

        self.assertEqual(state["peak"], 1)

    async def test_failed_refresh_releases_lock(self):
        """A refresh that raises must not leave the lock held"""
        wrapper = AsyncVintedWrapper(BASE_URL, make_session())
        fresh = VintedSession(cookies={SESSION_COOKIE_NAME: "fresh"}, anon_id="f")

        with patch.object(
            AsyncVintedWrapper,
            "fetch_session",
            new=AsyncMock(side_effect=[RuntimeError("boom"), fresh]),
        ):
            with self.assertRaises(RuntimeError):
                await wrapper.refresh_session()
            self.assertIs(await wrapper.refresh_session(), fresh)
