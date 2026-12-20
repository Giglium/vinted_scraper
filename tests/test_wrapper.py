# jscpd:ignore-start
# pylint: disable=protected-access,duplicate-code,too-many-public-methods
"""
Test the Vinted Wrapper class
"""

import logging
import unittest
from unittest.mock import patch

import httpx
from src.vinted_scraper import VintedScraper, VintedWrapper
from src.vinted_scraper.errors import (
    VintedHTTPError,
    VintedNetworkError,
    VintedValidationError,
)
from src.vinted_scraper.models import VintedItem, VintedJsonModel
from src.vinted_scraper.utils import SESSION_COOKIE_NAME
from tests.utils import (
    BASE_URL,
    COOKIE_VALUE,
    USER_AGENT,
    ClientPatchMixin,
    create_mock,
    make_session,
    read_html_from_file,
    setup_mock_cookie_stream,
    setup_mock_get,
    setup_mock_stream,
    setup_two_clients,
)


class TestVintedWrapper(ClientPatchMixin, unittest.TestCase):
    """
    Test the Vinted Wrapper class with a Mock for the API call
    """

    client_target = "src.vinted_scraper._wrapper.httpx.Client"

    def test_constructor(self):
        """
        Ensure that the constructor:
         - correctly sets the session cookie and user agent
         - raises an error if the base URL is not valid
         - logs the correct error message
        """
        wrapper = VintedWrapper(BASE_URL, make_session(), USER_AGENT)
        # baseurl is normalized to its www. site form
        self.assertEqual(wrapper.baseurl, "https://www.fakeurl.com")
        self.assertEqual(wrapper.session.cookies, {SESSION_COOKIE_NAME: COOKIE_VALUE})
        self.assertEqual(wrapper.user_agent, USER_AGENT)
        self.assertEqual(self.mock_client.return_value.get.call_count, 0)

        with self.assertLogs(level=logging.INFO) as cm:
            wrong_url = "wrong url"
            with self.assertRaises(VintedValidationError) as ctx:
                VintedWrapper(wrong_url)
            self.assertEqual(ctx.exception.value, wrong_url)

            self.assertEqual(
                cm.output,
                [
                    (
                        "ERROR:src.vinted_scraper.errors._base:"
                        f"'{wrong_url}' is not a valid url, please check it!"
                    )
                ],
            )

    def test_search(self):
        """Test search method"""
        setup_mock_get(self.mock_client, {"items": []})

        wrapper = VintedWrapper(BASE_URL, make_session())
        result = wrapper.search({"search_text": "test"})

        self.assertEqual(result, {"items": []})
        self.mock_client.return_value.get.assert_called_once()
        self.assertIn("search_text", str(self.mock_client.return_value.get.call_args))

    def test_search_uses_api_client_with_tokens(self):
        """search() routes to the api. client and forwards the tokens."""
        site, api = setup_two_clients(self.mock_client, {"items": []})

        wrapper = VintedWrapper(
            "https://www.fakeurl.com",
            make_session(csrf_token="the-csrf", anon_id="the-anon"),
        )
        wrapper.search({"search_text": "test"})

        # the api client was used, not the site client
        api.get.assert_called_once()
        site.get.assert_not_called()
        args, kwargs = api.get.call_args
        # the endpoint stays relative; the api client base_url supplies the host
        self.assertEqual(args[0], "/svc-catalogue/items")
        headers = kwargs["headers"]
        self.assertEqual(headers["X-Csrf-Token"], "the-csrf")
        self.assertEqual(headers["X-Anon-Id"], "the-anon")
        self.assertEqual(headers["X-Next-App"], "marketplace-web")

    def test_search_logs_catalog_host(self):
        """The request log shows the api. catalog host + relative endpoint."""
        _, _ = setup_two_clients(self.mock_client, {"items": []})

        wrapper = VintedWrapper("https://www.fakeurl.com", make_session())
        with self.assertLogs(level=logging.DEBUG) as cm:
            wrapper.search({"search_text": "test"})

        request_lines = [ln for ln in cm.output if "API Request: GET" in ln]
        self.assertTrue(request_lines)
        for line in request_lines:
            self.assertIn("/svc-catalogue/items", line)

    def test_item(self):
        """item reads metadata from the public item page head."""
        setup_mock_stream(self.mock_client, text=read_html_from_file("item_page_dummy"))

        wrapper = VintedWrapper(BASE_URL, make_session())
        result = wrapper.item("123")

        self.assertEqual(result["title"], "A game")
        self.assertIn("Jumbling tower game.", result["description"])
        self.assertEqual(result["url"], "https://www.fakeurl.com/item/item_id")
        self.assertEqual(result["image"], "https://www.fakeurl.com/a.jpg")
        # the item endpoint is a document navigation, not the JSON API
        self.assertIn("/items/123", str(self.mock_client.return_value.stream.call_args))

    def test_item_raises_on_error(self):
        """item raises RuntimeError when the page cannot be fetched."""
        setup_mock_stream(self.mock_client, status_code=403, text="")

        wrapper = VintedWrapper(BASE_URL, make_session())
        with self.assertRaises(RuntimeError):
            wrapper.item("123")

    def test_curl_401_retry(self):
        """Test curl method with 401 response triggers cookie refresh.

        The API call uses ``.get`` while the cookie refresh streams the landing
        page via ``.stream``, so the two paths use different mocked methods.
        """
        self.mock_client.return_value.get.side_effect = [
            create_mock(status_code=401, text=""),
            create_mock({"success": True}),
        ]
        setup_mock_cookie_stream(self.mock_client)

        wrapper = VintedWrapper(BASE_URL, make_session())
        result = wrapper.curl("/test")

        self.assertEqual(result, {"success": True})
        self.assertEqual(self.mock_client.return_value.get.call_count, 2)
        self.mock_client.return_value.stream.assert_called_once()

    def test_curl_error(self):
        """Test curl method with non-200/401 response"""
        setup_mock_get(self.mock_client, status_code=500, text="")

        wrapper = VintedWrapper(BASE_URL, make_session())
        with self.assertRaises(RuntimeError) as ctx:
            wrapper.curl("/test")
        self.assertIn("500", str(ctx.exception))
        self.assertIsInstance(ctx.exception, RuntimeError)

    def test_curl_network_error(self):
        """A transport failure in curl becomes VintedNetworkError."""
        cause = httpx.ConnectTimeout("timed out")
        self.mock_client.return_value.get.side_effect = cause
        wrapper = VintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(VintedNetworkError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            wrapper.curl("/test")
        self.assertIs(ctx.exception.__cause__, cause)
        self.assertEqual(ctx.exception.endpoint, "/test")
        self.assertIn("ConnectTimeout: timed out", str(ctx.exception))

    def test_item_network_error(self):
        """A transport failure while streaming a page becomes VintedNetworkError."""
        self.mock_client.return_value.stream.side_effect = httpx.ReadTimeout("slow")
        wrapper = VintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(VintedNetworkError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            wrapper.item("123")
        self.assertIsInstance(ctx.exception.__cause__, httpx.ReadTimeout)

    def test_curl_json_not_an_object(self):
        """Valid JSON that is not an object is rejected, keeping the dict contract."""
        setup_mock_get(self.mock_client, json_data=[1, 2], text="[1, 2]")
        wrapper = VintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(VintedHTTPError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            wrapper.curl("/test")
        self.assertIn("expected an object, got list", str(ctx.exception))
        self.assertEqual(ctx.exception.body, "[1, 2]")

    def test_curl_invalid_json(self):
        """Test curl method with invalid JSON response"""
        setup_mock_get(self.mock_client, text="invalid")
        self.mock_client.return_value.get.return_value.json.side_effect = ValueError(
            "Invalid JSON"
        )

        wrapper = VintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(RuntimeError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            wrapper.curl("/test")
        self.assertIn("JSON", str(ctx.exception))
        self.assertIsInstance(ctx.exception, VintedHTTPError)
        self.assertEqual(ctx.exception.body, "invalid")

    def test_refresh_session_no_cookie_in_response(self):
        """A 200 without a cookie is unusable: it warns and then raises."""
        setup_mock_cookie_stream(self.mock_client, with_cookie=False)
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = VintedWrapper(BASE_URL, make_session())
        with (
            self.assertLogs(level=logging.WARNING) as cm,
            self.assertRaises(RuntimeError),
        ):
            wrapper.refresh_session(retries=1)
        self.assertTrue(any("cookies" in line for line in cm.output))

    def test_refresh_session_non_200_status(self):
        """refresh_session raises on a non-200 landing-page status."""
        setup_mock_cookie_stream(self.mock_client, status_code=500, with_cookie=False)
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = VintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(RuntimeError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            wrapper.refresh_session(retries=1)
        self.assertIn("500", str(ctx.exception))
        self.assertIsInstance(ctx.exception, RuntimeError)

    @patch("src.vinted_scraper._wrapper.time.sleep")
    def test_refresh_session_retries_with_sleep(self, mock_sleep):
        """refresh_session sleeps between retries on non-200 responses."""
        setup_mock_cookie_stream(self.mock_client, status_code=500, with_cookie=False)
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = VintedWrapper(BASE_URL, make_session())
        with self.assertRaises(RuntimeError), self.assertLogs(level=logging.ERROR):
            wrapper.refresh_session(retries=2)
        mock_sleep.assert_called_once()

    @patch("src.vinted_scraper._wrapper.time.sleep")
    def test_refresh_session_429_does_not_retry(self, mock_sleep):
        """A landing-page 429 raises at once: no retry, no sleep."""
        setup_mock_cookie_stream(
            self.mock_client,
            status_code=429,
            with_cookie=False,
            headers={"Retry-After": "30"},
        )
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = VintedWrapper(BASE_URL, make_session())
        with (
            self.assertRaises(VintedHTTPError) as ctx,
            self.assertLogs(level=logging.ERROR),
        ):
            wrapper.refresh_session(retries=3)
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertEqual(ctx.exception.retry_after, 30)
        self.assertEqual(self.mock_client.return_value.stream.call_count, 1)
        mock_sleep.assert_not_called()

    def test_fetch_session_returns_all_identifiers(self):
        """fetch_session returns cookies and anon id (CSRF is not auto-fetched)."""
        setup_mock_cookie_stream(self.mock_client, headers={"X-Anon-Id": "anon-42"})
        self.mock_client.return_value.base_url = BASE_URL

        session = VintedWrapper.fetch_session(
            self.mock_client.return_value, {}, [SESSION_COOKIE_NAME]
        )
        self.assertEqual(session.cookies, {SESSION_COOKIE_NAME: COOKIE_VALUE})
        self.assertEqual(session.anon_id, "anon-42")
        # The CSRF token is intentionally not parsed from the landing page.
        self.assertIsNone(session.csrf_token)

    def test_fetch_session_without_cookie_raises(self):
        """A 200 without a cookie is unusable, so fetch_session raises."""
        setup_mock_cookie_stream(self.mock_client, with_cookie=False)
        self.mock_client.return_value.base_url = BASE_URL

        with self.assertLogs(level=logging.WARNING), self.assertRaises(RuntimeError):
            VintedWrapper.fetch_session(
                self.mock_client.return_value, {}, [SESSION_COOKIE_NAME], retries=1
            )

    def test_refresh_session_stores_tokens_and_returns_session(self):
        """refresh_session stores the cookies + anon id and returns the session."""
        setup_mock_cookie_stream(self.mock_client, headers={"X-Anon-Id": "anon-42"})
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = VintedWrapper(BASE_URL, make_session())
        session = wrapper.refresh_session()

        self.assertEqual(wrapper.session.anon_id, "anon-42")
        self.assertEqual(session.anon_id, "anon-42")
        self.assertIsNone(session.csrf_token)
        self.assertEqual(session.cookies, {SESSION_COOKIE_NAME: COOKIE_VALUE})
        self.assertEqual(wrapper.session.cookies, {SESSION_COOKIE_NAME: COOKIE_VALUE})

    def test_fetch_session_missing_anon_warns_and_raises(self):
        """A 200 with a cookie but no anon id is unusable: it warns and raises."""
        setup_mock_cookie_stream(self.mock_client, headers={})
        self.mock_client.return_value.base_url = BASE_URL

        wrapper = VintedWrapper(BASE_URL, make_session())
        with (
            self.assertLogs(level=logging.WARNING) as cm,
            self.assertRaises(RuntimeError),
        ):
            wrapper.refresh_session(retries=1)
        self.assertTrue(any("anon_id" in line for line in cm.output))

    def test_context_manager(self):
        """Test context manager __enter__ and __exit__ close both clients."""
        site, api = setup_two_clients(self.mock_client)
        with VintedWrapper(BASE_URL, make_session()) as wrapper:
            self.assertIsInstance(wrapper, VintedWrapper)
        site.close.assert_called_once()
        api.close.assert_called_once()


class TestVintedScraper(ClientPatchMixin, unittest.TestCase):
    """Test VintedScraper class"""

    client_target = "src.vinted_scraper._wrapper.httpx.Client"

    def test_search_returns_vinted_items(self):
        """Test search method returns VintedItem objects"""
        setup_mock_get(self.mock_client, {"items": [{"id": 1, "title": "Test"}]})

        scraper = VintedScraper(BASE_URL, make_session())
        result = scraper.search({"search_text": "test"})

        self.assertIsInstance(result, list)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].id, 1)
        self.assertEqual(result[0].title, "Test")

    def test_item_returns_vinted_item(self):
        """Test item method returns VintedItem object"""
        setup_mock_stream(self.mock_client, text=read_html_from_file("item_page_dummy"))

        scraper = VintedScraper(BASE_URL, make_session())
        result = scraper.item("123")

        self.assertEqual(result.title, "A game")
        self.assertIn("Jumbling tower game.", result.description)
        self.mock_client.return_value.stream.assert_called_once()

    def test_curl_returns_vinted_base(self):
        """Test curl method returns VintedJsonModel object"""
        setup_mock_get(self.mock_client, {"data": "test", "value": 42})

        scraper = VintedScraper(BASE_URL, make_session())
        result = scraper.curl("/test/endpoint")

        self.assertIsInstance(result, VintedJsonModel)
        self.assertEqual(result.json_data["data"], "test")
        self.assertEqual(result.json_data["value"], 42)
        self.mock_client.return_value.get.assert_called_once()

    def test_enrich_populates_description(self):
        """Test enrich method fetches description and populates item."""
        html = '<meta property="og:description" content="Nice shoes - size 42 leather">'
        setup_mock_stream(self.mock_client, text=html)

        scraper = VintedScraper(BASE_URL, make_session())
        item = VintedItem(json_data={"id": 456, "title": "Nice shoes"})
        result = scraper.enrich(item)

        self.assertIs(result, item)
        self.assertEqual(result.description, "size 42 leather")

    def test_enrich_no_description_found(self):
        """Test enrich does not set description when og:description is missing."""
        html = "<html><head></head><body></body></html>"
        setup_mock_stream(self.mock_client, text=html)

        scraper = VintedScraper(BASE_URL, make_session())
        item = VintedItem(json_data={"id": 789, "title": "Some item"})
        result = scraper.enrich(item)

        self.assertIs(result, item)
        self.assertIsNone(result.description)


class TestVintedWrapperLocale(ClientPatchMixin, unittest.TestCase):
    """Locale resolution: constructor override, session locale, URL fallback."""

    client_target = "src.vinted_scraper._wrapper.httpx.Client"

    def test_locale_prefers_constructor_override(self):
        """An explicit locale= wins over the session and the URL fallback."""
        wrapper = VintedWrapper(BASE_URL, make_session(anon_id="a"), locale="en-US")
        wrapper.session.locale = "cs-CZ"
        self.assertEqual(wrapper._locale(), "en-US")

    def test_locale_uses_session_locale(self):
        """Without an override, the locale read from the session is used."""
        wrapper = VintedWrapper(BASE_URL, make_session(anon_id="a"))
        wrapper.session.locale = "cs-CZ"
        self.assertEqual(wrapper._locale(), "cs-CZ")

    def test_locale_falls_back_to_base_url(self):
        """With neither override nor session locale, guess from the base URL."""
        wrapper = VintedWrapper("https://www.vinted.cz", make_session(anon_id="a"))
        # make_session() leaves locale=None, so the URL fallback applies
        self.assertEqual(wrapper._locale(), "cs-CZ")

    def test_fetched_session_carries_html_lang_locale(self):
        """A fetched session picks up the locale from the page's <html lang>."""
        setup_mock_cookie_stream(
            self.mock_client,
            headers={"X-Anon-Id": "anon-42"},
            html='<html lang="cs-CZ"><head></head>',
        )
        self.mock_client.return_value.base_url = BASE_URL

        session = VintedWrapper.fetch_session(
            self.mock_client.return_value, {}, [SESSION_COOKIE_NAME]
        )
        self.assertEqual(session.locale, "cs-CZ")

    def test_fetch_session_without_html_lang_warns(self):
        """A page without <html lang> yields a usable session but warns."""
        setup_mock_cookie_stream(
            self.mock_client,
            headers={"X-Anon-Id": "anon-42"},
            html="<html><head></head>",
        )
        self.mock_client.return_value.base_url = BASE_URL

        with self.assertLogs(level=logging.WARNING) as cm:
            session = VintedWrapper.fetch_session(
                self.mock_client.return_value, {}, [SESSION_COOKIE_NAME]
            )
        self.assertIsNone(session.locale)
        self.assertTrue(any("locale" in line for line in cm.output))


if __name__ == "__main__":
    unittest.main()
# jscpd:ignore-end
