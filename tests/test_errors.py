"""Tests for the errors package."""

import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
from src.vinted_scraper import VintedError as RootVintedError
from src.vinted_scraper._session import raise_session_error
from src.vinted_scraper.errors import (
    VintedError,
    VintedHTTPError,
    VintedNetworkError,
    VintedValidationError,
)


class TestVintedError(unittest.TestCase):
    """Test suite for the error hierarchy."""

    def test_hierarchy(self):
        """Every error is a VintedError and a RuntimeError."""
        self.assertIs(RootVintedError, VintedError)
        for cls in (VintedHTTPError, VintedNetworkError, VintedValidationError):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(issubclass(cls, VintedError))
                self.assertTrue(issubclass(cls, RuntimeError))

    def test_validation_error(self):
        """The validation error keeps the rejected value and logs once."""
        with self.assertLogs("src.vinted_scraper.errors._base", "ERROR") as cm:
            error = VintedValidationError("bad url", "ftp://x")
        self.assertEqual(str(error), "bad url")
        self.assertEqual(error.value, "ftp://x")
        self.assertEqual(cm.output, ["ERROR:src.vinted_scraper.errors._base:bad url"])


class TestVintedHTTPError(unittest.TestCase):
    """Test suite for the VintedHTTPError model."""

    def test_exposes_response_data(self):
        """Status code, headers and body come from the response."""
        response = httpx.Response(429, headers={"Retry-After": "30"})
        error = VintedHTTPError("rate limited", "/x", response, "slow down")
        self.assertIsInstance(error, RuntimeError)
        self.assertEqual(str(error), "rate limited")
        self.assertEqual(error.status_code, 429)
        self.assertEqual(error.headers["retry-after"], "30")
        self.assertEqual(error.body, "slow down")
        self.assertEqual(error.endpoint, "/x")

    def test_without_response(self):
        """No response yields no status code and empty headers."""
        error = VintedHTTPError("no response", "https://www.vinted.com")
        self.assertIsNone(error.status_code)
        self.assertEqual(len(error.headers), 0)
        self.assertEqual(error.body, "")

    def test_logs_on_creation(self):
        """Creating the error logs its message at ERROR level."""
        with self.assertLogs("src.vinted_scraper.errors._base", "ERROR") as cm:
            error = VintedHTTPError("boom", "/x")
        self.assertEqual(str(error), "boom")
        self.assertIn("boom", cm.output[0])

    def test_session_error_messages(self):
        """The session error states the actual reason for each failure."""
        cases = [
            (None, "no response received"),
            (httpx.Response(503), "status code 503, expected 200"),
            (httpx.Response(200), "status code 200 but the page did not hand over"),
            (httpx.Response(429), "rate limited (status code 429)."),
            (
                httpx.Response(429, headers={"Retry-After": "30"}),
                "rate limited (status code 429, Retry-After: 30).",
            ),
        ]
        for response, expected in cases:
            with self.subTest(expected=expected), self.assertLogs(level="ERROR"):
                with self.assertRaises(VintedHTTPError) as ctx:
                    raise_session_error("https://www.vinted.com", response, "<html")
                self.assertIn(expected, str(ctx.exception))
                self.assertNotIn("different from", str(ctx.exception))
                self.assertEqual(ctx.exception.body, "<html")

    def test_retry_after(self):
        """Retry-After is parsed from seconds or an HTTP date."""
        future = format_datetime(
            datetime.now(timezone.utc) + timedelta(seconds=120), usegmt=True
        )
        cases = [
            ("30", 30),
            (" 7 ", 7),
            ("Wed, 21 Oct 2015 07:28:00 GMT", 0),  # past date
            ("Wed, 21 Oct 2015 07:28:00 -0000", 0),  # naive date, read as GMT
            ("soon", None),
            ("", None),
            (None, None),
        ]
        for value, expected in cases:
            headers = {} if value is None else {"Retry-After": value}
            with self.subTest(value=value), self.assertLogs(level="ERROR"):
                error = VintedHTTPError("x", "/x", httpx.Response(429, headers=headers))
                self.assertEqual(error.retry_after, expected)
        with self.assertLogs(level="ERROR"):
            error = VintedHTTPError(
                "x", "/x", httpx.Response(429, headers={"Retry-After": future})
            )
        self.assertTrue(115 <= error.retry_after <= 120)
        with self.assertLogs(level="ERROR"):
            self.assertIsNone(VintedHTTPError("x", "/x").retry_after)

    def test_is_challenge(self):
        """is_challenge reads the Cloudflare cf-mitigated header."""
        cases = [
            ({"cf-mitigated": "challenge"}, True),
            ({"CF-Mitigated": " Challenge "}, True),
            ({"cf-mitigated": "block"}, False),
            ({}, False),
        ]
        for headers, expected in cases:
            with self.subTest(headers=headers), self.assertLogs(level="ERROR"):
                error = VintedHTTPError("x", "/x", httpx.Response(403, headers=headers))
                self.assertIs(error.is_challenge, expected)
        with self.assertLogs(level="ERROR"):
            self.assertFalse(VintedHTTPError("x", "/x").is_challenge)

    def test_network_error(self):
        """The network error is a VintedError carrying the endpoint."""
        with self.assertLogs(level="ERROR"):
            error = VintedNetworkError("boom", "/x")
        self.assertIsInstance(error, VintedError)
        self.assertEqual(error.endpoint, "/x")


if __name__ == "__main__":
    unittest.main()
