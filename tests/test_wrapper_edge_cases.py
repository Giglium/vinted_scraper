# jscpd:ignore-start
# pylint: disable=protected-access,duplicate-code
"""
Additional test cases for edge cases and error scenarios
"""

import logging
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from src.vinted_scraper import VintedScraper, VintedWrapper
from src.vinted_scraper.errors import VintedValidationError
from src.vinted_scraper.models import VintedSession
from src.vinted_scraper.utils import SESSION_COOKIE_NAME
from tests.utils import (
    BASE_URL,
    COOKIE_VALUE,
    ClientPatchMixin,
    create_mock,
    make_session,
    read_html_from_file,
    setup_mock_cookie_stream,
    setup_mock_get,
    setup_mock_stream,
    setup_two_clients,
)


class TestVintedWrapperEdgeCases(ClientPatchMixin, unittest.TestCase):
    """Test edge cases and error scenarios"""

    client_target = "src.vinted_scraper._wrapper.httpx.Client"

    def test_search_with_empty_params(self):
        """Test search with empty parameters"""
        setup_mock_get(self.mock_client, {"items": []})

        wrapper = VintedWrapper(BASE_URL, make_session())
        result = wrapper.search({})
        self.assertEqual(result, {"items": []})

    def test_search_with_none_params(self):
        """Test search with None parameters"""
        setup_mock_get(self.mock_client, {"items": []})

        wrapper = VintedWrapper(BASE_URL, make_session())
        result = wrapper.search(None)
        self.assertEqual(result, {"items": []})

    def test_item_with_invalid_id(self):
        """Test item method with various ID formats"""
        setup_mock_stream(self.mock_client, text=read_html_from_file("item_page_dummy"))

        wrapper = VintedWrapper(BASE_URL, make_session())

        # Test with string ID
        result = wrapper.item("123")
        self.assertEqual(result["title"], "A game")
        self.assertIn("/items/123", str(self.mock_client.return_value.stream.call_args))

        # Test with numeric ID
        result = wrapper.item(123)
        self.assertEqual(result["title"], "A game")
        self.assertIn("/items/123", str(self.mock_client.return_value.stream.call_args))

    def test_curl_with_special_characters_in_params(self):
        """Test curl with special characters in parameters"""
        setup_mock_get(self.mock_client, {"success": True})

        wrapper = VintedWrapper(BASE_URL, make_session())
        result = wrapper.curl("/test", {"query": "test&special=chars"})
        self.assertEqual(result, {"success": True})

    def test_curl_rejects_non_relative_endpoints(self):
        """curl must not send requests to another host"""
        setup_mock_get(self.mock_client, {"success": True})
        wrapper = VintedWrapper(BASE_URL, make_session())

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
                    wrapper.curl(endpoint)
                self.assertIn("is not a valid endpoint", str(ctx.exception))
                self.assertIn(endpoint, str(ctx.exception))
                self.assertEqual(ctx.exception.value, endpoint)

        self.mock_client.return_value.get.assert_not_called()

    def test_curl_accepts_relative_endpoint(self):
        """A plain relative path is accepted"""
        setup_mock_get(self.mock_client, {"success": True})

        wrapper = VintedWrapper(BASE_URL, make_session())
        self.assertEqual(wrapper.curl("/ok/path"), {"success": True})

    def test_multiple_401_retries_then_success(self):
        """Test multiple 401 responses before success.

        API calls use ``.get``; each 401 triggers a streamed cookie refresh
        (``.stream``), so the two paths are mocked independently.
        """
        self.mock_client.return_value.get.side_effect = [
            create_mock(status_code=401, text=""),
            create_mock(status_code=401, text=""),
            create_mock({"success": True}),
        ]
        setup_mock_cookie_stream(self.mock_client)

        wrapper = VintedWrapper(BASE_URL, make_session())
        result = wrapper.curl("/test")
        self.assertEqual(result, {"success": True})
        self.assertEqual(self.mock_client.return_value.get.call_count, 3)
        self.assertEqual(self.mock_client.return_value.stream.call_count, 2)

    def test_401_retry_exhaustion(self):
        """Test that curl raises after DEFAULT_RETRIES consecutive 401s"""
        # Every API GET returns 401; each 401 triggers a streamed cookie refresh
        # that succeeds, so the loop is bounded by DEFAULT_RETRIES.
        self.mock_client.return_value.get.return_value = create_mock(
            status_code=401, text=""
        )
        setup_mock_cookie_stream(self.mock_client)

        wrapper = VintedWrapper(BASE_URL, make_session())
        with self.assertRaises(RuntimeError) as ctx:
            wrapper.curl("/test")
        self.assertIn("401", str(ctx.exception))

    def test_scraper_with_empty_items_list(self):
        """Test VintedScraper with empty items list"""
        setup_mock_get(self.mock_client, {"items": []})

        scraper = VintedScraper(BASE_URL, make_session())
        result = scraper.search({"search_text": "nonexistent"})
        self.assertIsInstance(result, list)
        self.assertEqual(len(result), 0)

    def test_scraper_with_malformed_item_data(self):
        """Test VintedScraper handles malformed item data gracefully"""
        setup_mock_get(
            self.mock_client,
            {
                "items": [
                    {"id": 1},
                    {"title": "Test"},
                    {},
                ]
            },
        )

        scraper = VintedScraper(BASE_URL, make_session())
        result = scraper.search({"search_text": "test"})
        self.assertIsInstance(result, list)
        self.assertEqual(len(result), 3)

    def test_wrapper_close_on_exception(self):
        """Test that both clients are closed even when an exception occurs."""
        site, api = setup_two_clients(self.mock_client)
        api.get.side_effect = RuntimeError("Network error")

        wrapper = VintedWrapper(BASE_URL, make_session())
        with self.assertRaises(RuntimeError), wrapper:
            wrapper.search({})

        site.close.assert_called_once()
        api.close.assert_called_once()

    def test_constructor_with_none_user_agent(self):
        """Test constructor generates user agent when None provided"""
        wrapper = VintedWrapper(BASE_URL, make_session(), None)
        self.assertIsNotNone(wrapper.user_agent)
        self.assertIsInstance(wrapper.user_agent, str)
        self.assertGreater(len(wrapper.user_agent), 0)

    def test_constructor_auto_fetch_cookie(self):
        """Constructor auto-fetches the session when no identity part is given."""
        setup_mock_cookie_stream(self.mock_client)
        wrapper = VintedWrapper(BASE_URL)
        self.assertEqual(wrapper.session.cookies, {SESSION_COOKIE_NAME: COOKIE_VALUE})
        self.mock_client.return_value.stream.assert_called_once()

    def test_constructor_skips_fetch_when_only_token_given(self):
        """Providing any identity part (e.g. csrf_token) skips the fetch."""
        setup_mock_cookie_stream(self.mock_client)
        wrapper = VintedWrapper(
            BASE_URL, make_session(cookie=False, csrf_token="the-csrf")
        )
        self.assertEqual(wrapper.session.csrf_token, "the-csrf")
        self.assertEqual(wrapper.session.cookies, {})
        self.mock_client.return_value.stream.assert_not_called()

    def test_constructor_keeps_explicit_cookie_names(self):
        """An explicit cookie_names is kept instead of the default."""
        setup_mock_cookie_stream(self.mock_client)
        wrapper = VintedWrapper(BASE_URL, make_session(), cookie_names=["custom"])
        self.assertEqual(wrapper.cookie_names, ["custom"])

    def test_item_without_session_sends_no_cookie(self):
        """item() works when the wrapper has no session (no Cookie header)."""
        setup_mock_stream(self.mock_client, text=read_html_from_file("item_page_dummy"))

        wrapper = VintedWrapper(BASE_URL, make_session())
        wrapper.session = None  # simulate a wrapper without a resolved session
        result = wrapper.item("123")

        self.assertEqual(result["title"], "A game")
        _, kwargs = self.mock_client.return_value.stream.call_args
        self.assertNotIn("Cookie", kwargs["headers"])

    def test_item_head_tag_split_across_chunks(self):
        """item() detects </head> even when it spans two chunks."""
        html = read_html_from_file("item_page_dummy")
        # Split so "</head>" is broken across boundaries: "</he" | "ad>..."
        split_idx = html.lower().index("</head>") + 4  # after "</he"
        chunk1 = html[:split_idx]
        chunk2 = html[split_idx:]
        setup_mock_stream(self.mock_client, chunks=[chunk1, chunk2])

        wrapper = VintedWrapper(BASE_URL, make_session())
        result = wrapper.item("123")

        self.assertEqual(result["title"], "A game")
        self.assertIn("Jumbling tower game.", result["description"])

    def test_item_head_tag_split_single_char_boundary(self):
        """item() detects </head> split at each possible single-char boundary."""
        html = read_html_from_file("item_page_dummy")
        head_idx = html.lower().index("</head>")

        # Split right after "<" — the rest "/head>..." is in chunk2
        chunk1 = html[: head_idx + 1]
        chunk2 = html[head_idx + 1 :]
        setup_mock_stream(self.mock_client, chunks=[chunk1, chunk2])

        wrapper = VintedWrapper(BASE_URL, make_session())
        result = wrapper.item("123")

        self.assertEqual(result["title"], "A game")


if __name__ == "__main__":
    unittest.main()
# jscpd:ignore-end


class TestVintedWrapperConcurrent401(ClientPatchMixin, unittest.TestCase):
    """Concurrent 401s must trigger a single session refresh"""

    client_target = "src.vinted_scraper._wrapper.httpx.Client"

    def test_concurrent_401_refreshes_once(self):
        """N threads failing with the same stale session fetch one new session"""
        workers = 5
        barrier = threading.Barrier(workers)
        fresh = VintedSession(cookies={SESSION_COOKIE_NAME: "fresh"}, anon_id="new")

        def fake_get(*_args, headers=None, **_kwargs):
            if COOKIE_VALUE in str(headers):
                barrier.wait(timeout=5)  # every thread sees the 401 first
                return create_mock(status_code=401, text="")
            return create_mock({"success": True})

        self.mock_client.return_value.get.side_effect = fake_get
        wrapper = VintedWrapper(BASE_URL, make_session())

        def slow_fetch(*_args, **_kwargs):
            time.sleep(0.05)  # keep the refresh in flight so the race can open
            return fresh

        with (
            patch.object(
                VintedWrapper, "fetch_session", side_effect=slow_fetch
            ) as fetch,
            ThreadPoolExecutor(max_workers=workers) as pool,
        ):
            results = list(pool.map(lambda _: wrapper.curl("/test"), range(workers)))

        self.assertEqual(results, [{"success": True}] * workers)
        self.assertEqual(fetch.call_count, 1)
        self.assertIs(wrapper.session, fresh)

    def test_explicit_refresh_always_fetches(self):
        """refresh_session() without stale_session keeps refreshing every call"""
        fresh = VintedSession(cookies={SESSION_COOKIE_NAME: "fresh"}, anon_id="new")
        wrapper = VintedWrapper(BASE_URL, make_session())

        with patch.object(VintedWrapper, "fetch_session", return_value=fresh) as fetch:
            wrapper.refresh_session()
            wrapper.refresh_session()

        self.assertEqual(fetch.call_count, 2)

    def test_stale_session_already_replaced_skips_fetch(self):
        """A stale session that was already replaced returns the current one"""
        old = make_session()
        wrapper = VintedWrapper(BASE_URL, old)
        newer = VintedSession(cookies={SESSION_COOKIE_NAME: "newer"}, anon_id="n")
        wrapper.session = newer

        with patch.object(VintedWrapper, "fetch_session") as fetch:
            result = wrapper.refresh_session(stale_session=old)

        fetch.assert_not_called()
        self.assertIs(result, newer)
        self.assertIs(wrapper.session, newer)

    def test_stale_session_still_current_fetches(self):
        """A stale session that is still the current one is refreshed"""
        old = make_session()
        wrapper = VintedWrapper(BASE_URL, old)
        fresh = VintedSession(cookies={SESSION_COOKIE_NAME: "fresh"}, anon_id="f")

        with patch.object(VintedWrapper, "fetch_session", return_value=fresh) as fetch:
            result = wrapper.refresh_session(stale_session=old)

        fetch.assert_called_once()
        self.assertIs(result, fresh)
        self.assertIs(wrapper.session, fresh)

    def test_refreshes_never_overlap(self):
        """Concurrent explicit refreshes run one at a time"""
        workers = 5
        wrapper = VintedWrapper(BASE_URL, make_session())
        state = {"active": 0, "peak": 0}
        guard = threading.Lock()

        def fetch(*_args, **_kwargs):
            with guard:
                state["active"] += 1
                state["peak"] = max(state["peak"], state["active"])
            time.sleep(0.02)
            with guard:
                state["active"] -= 1
            return make_session()

        with patch.object(VintedWrapper, "fetch_session", side_effect=fetch):
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(lambda _: wrapper.refresh_session(), range(workers)))

        self.assertEqual(state["peak"], 1)

    def test_failed_refresh_releases_lock(self):
        """A refresh that raises must not leave the lock held"""
        wrapper = VintedWrapper(BASE_URL, make_session())
        fresh = VintedSession(cookies={SESSION_COOKIE_NAME: "fresh"}, anon_id="f")

        with patch.object(
            VintedWrapper, "fetch_session", side_effect=[RuntimeError("boom"), fresh]
        ):
            with self.assertRaises(RuntimeError):
                wrapper.refresh_session()
            self.assertIs(wrapper.refresh_session(), fresh)
