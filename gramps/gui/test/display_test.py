"""Unittest for display.py."""

import os
import sys
import types
import unittest
from unittest.mock import patch
from ..display import display_help, display_url
from gramps.gen.const import URL_WIKISTRING


class Test_display_help(unittest.TestCase):

    def test_page(self):
        with patch("gramps.gui.display.display_url") as mock:
            display_help("page")
            mock.assert_called_with(URL_WIKISTRING + "page")

    def test_page_section(self):
        with patch("gramps.gui.display.display_url") as mock:
            display_help("page", "section")
            mock.assert_called_with(URL_WIKISTRING + "page#section")


class Test_display_url(unittest.TestCase):
    """Test routing URLs to the optional internal HTML view."""

    def _bridge(self, result=True, error=None):
        def route_url(_url):
            if error:
                raise error
            return result

        return types.SimpleNamespace(
            HtmlBridge=types.SimpleNamespace(route_url=route_url)
        )

    @patch("gramps.gui.display.webbrowser.open_new_tab")
    def test_external_browser_when_html_disabled(self, mock_open):
        """URLs use the external browser when GRAMPS_HTML is unset."""
        with patch.dict(os.environ, {}, clear=True):
            display_url("https://example.com")
        mock_open.assert_called_once_with("https://example.com")

    @patch("gramps.gui.display.webbrowser.open_new_tab")
    def test_internal_browser_when_html_enabled(self, mock_open):
        """URLs use the optional bridge when GRAMPS_HTML is enabled."""
        bridge = self._bridge()
        with patch.dict(os.environ, {"GRAMPS_HTML": "1"}):
            with patch.dict(sys.modules, {"gramps.gui.htmlbridge": bridge}):
                display_url("https://example.com")
        mock_open.assert_not_called()

    @patch("gramps.gui.display.webbrowser.open_new_tab")
    def test_external_fallback_when_bridge_declines(self, mock_open):
        """The external browser is used when the bridge declines the URL."""
        bridge = self._bridge(result=False)
        with patch.dict(os.environ, {"GRAMPS_HTML": "1"}):
            with patch.dict(sys.modules, {"gramps.gui.htmlbridge": bridge}):
                display_url("https://example.com")
        mock_open.assert_called_once_with("https://example.com")

    @patch("gramps.gui.display.webbrowser.open_new_tab")
    def test_non_http_url_stays_external(self, mock_open):
        """Non-HTTP URLs are never sent to the internal HTML view."""
        with patch.dict(os.environ, {"GRAMPS_HTML": "1"}):
            display_url("file:///tmp/example.html")
        mock_open.assert_called_once_with("file:///tmp/example.html")

    def test_page_section2(self):
        with patch("gramps.gui.display.display_url") as mock:
            display_help("page#section")
            mock.assert_called_with(URL_WIKISTRING + "page#section")

    def test_http_page(self):
        with patch("gramps.gui.display.display_url") as mock:
            display_help("https://page")
            mock.assert_called_with("https://page")

    def test_http_page_section(self):
        with patch("gramps.gui.display.display_url") as mock:
            display_help("https://page", "section")
            mock.assert_called_with("https://page#section")

    def test_http_page_section2(self):
        with patch("gramps.gui.display.display_url") as mock:
            display_help("https://page#section")
            mock.assert_called_with("https://page#section")

    def test_page_fr(self):
        with patch("gramps.gui.display.EXTENSION", "/fr"):
            with patch("gramps.gui.display.display_url") as mock:
                display_help("page")
                mock.assert_called_with(URL_WIKISTRING + "page/fr")

    def test_page_section_fr(self):
        with patch("gramps.gui.display.EXTENSION", "/fr"):
            with patch("gramps.gui.display.display_url") as mock:
                display_help("page", "section")
                mock.assert_called_with(URL_WIKISTRING + "page/fr#section")

    def test_page_section2_fr(self):
        with patch("gramps.gui.display.EXTENSION", "/fr"):
            with patch("gramps.gui.display.display_url") as mock:
                display_help("page#section")
                mock.assert_called_with(URL_WIKISTRING + "page/fr#section")

    def test_http_page_fr(self):
        with patch("gramps.gui.display.EXTENSION", "/fr"):
            with patch("gramps.gui.display.display_url") as mock:
                display_help("https://page")
                mock.assert_called_with("https://page/fr")

    def test_http_page_section_fr(self):
        with patch("gramps.gui.display.EXTENSION", "/fr"):
            with patch("gramps.gui.display.display_url") as mock:
                display_help("https://page", "section")
                mock.assert_called_with("https://page/fr#section")

    def test_http_page_section2_fr(self):
        with patch("gramps.gui.display.EXTENSION", "/fr"):
            with patch("gramps.gui.display.display_url") as mock:
                display_help("https://page#section")
                mock.assert_called_with("https://page/fr#section")


if __name__ == "__main__":
    unittest.main()
