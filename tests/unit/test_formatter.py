"""Tests for the Path & URL formatter utility module and cross-platform path helpers."""

import os
from unittest.mock import MagicMock

import pytest

from utils.formatter import (
    PathFormatter,
    URLFormatter,
    format_path,
    format_url,
)
from utils.path_utils import open_in_file_explorer


class TestPathFormatter:
    """Tests for PathFormatter class."""

    def test_normalize_mixed_slashes(self):
        """Test normalization of paths with mixed slashes."""
        path = "D://folder\\subfolder//file.txt"
        result = PathFormatter.normalize(path, style="windows")
        assert result == "D:\\folder\\subfolder\\file.txt"

        result = PathFormatter.normalize(path, style="unix")
        assert result == "D:/folder/subfolder/file.txt"

    def test_normalize_windows_path(self):
        """Test normalization of Windows paths."""
        path = "D:\\folder\\subfolder\\file.txt"

        result = PathFormatter.normalize(path, style="windows")
        assert result == "D:\\folder\\subfolder\\file.txt"

        result = PathFormatter.normalize(path, style="unix")
        assert result == "D:/folder/subfolder/file.txt"

    def test_normalize_unix_path(self):
        """Test normalization of Unix paths."""
        path = "/home/user/folder/file.txt"

        result = PathFormatter.normalize(path, style="unix")
        assert result == "/home/user/folder/file.txt"

        result = PathFormatter.normalize(path, style="windows")
        assert result == "\\home\\user\\folder\\file.txt"

    def test_normalize_unc_path(self):
        """Test normalization of UNC paths across Windows and Unix styles."""
        unc_win = "\\\\server\\share\\dir\\file.txt"
        assert PathFormatter.normalize(unc_win, style="windows") == "\\\\server\\share\\dir\\file.txt"
        assert PathFormatter.normalize(unc_win, style="unix") == "//server/share/dir/file.txt"

        unc_mixed = "//server\\share//dir\\file.txt"
        assert PathFormatter.normalize(unc_mixed, style="windows") == "\\\\server\\share\\dir\\file.txt"
        assert PathFormatter.normalize(unc_mixed, style="unix") == "//server/share/dir/file.txt"

    def test_normalize_with_quotes(self):
        """Test normalization of quoted paths."""
        path = '"D:\\folder\\file.txt"'
        result = PathFormatter.normalize(path, style="unix")
        assert result == "D:/folder/file.txt"

        path = "'D:/folder/file.txt'"
        result = PathFormatter.normalize(path, style="unix")
        assert result == "D:/folder/file.txt"

    def test_normalize_drive_letter_only(self):
        """Test normalization of drive letter paths."""
        path = "C:"
        result = PathFormatter.normalize(path)
        assert len(result) > 2
        assert PathFormatter.normalize(path, style="windows") == "C:\\"
        assert PathFormatter.normalize(path, style="unix") == "C:/"

    def test_to_windows(self):
        """Test conversion to Windows-style paths."""
        path = "D:/folder/subfolder/file.txt"
        result = PathFormatter.to_windows(path)
        assert result == "D:\\folder\\subfolder\\file.txt"

    def test_to_unix(self):
        """Test conversion to Unix-style paths."""
        path = "D:\\folder\\subfolder\\file.txt"
        result = PathFormatter.to_unix(path)
        assert result == "D:/folder/subfolder/file.txt"

    def test_to_uri(self):
        """Test conversion to file:// URI."""
        if os.name == "nt":
            path = "C:\\Users\\Documents\\file.txt"
        else:
            path = "/home/user/file.txt"

        result = PathFormatter.to_uri(path)
        assert result.startswith("file://")
        assert "/" in result

    def test_from_uri(self):
        """Test conversion from file:// URI."""
        uri = "file:///C:/Users/Documents/file.txt"
        result = PathFormatter.from_uri(uri)
        assert not result.startswith("file://")
        assert "Users" in result
        assert "Documents" in result

    def test_from_uri_with_localhost(self):
        """Test conversion from file:// URI with localhost."""
        uri = "file://localhost/C:/Users/file.txt"
        result = PathFormatter.from_uri(uri)
        assert not result.startswith("file://")
        assert "localhost" not in result

    def test_normalize_empty_path(self):
        """Test normalization of empty/None paths."""
        assert PathFormatter.normalize("") == ""
        assert PathFormatter.normalize(None) == ""

    def test_normalize_relative_path(self):
        """Test normalization of relative paths."""
        path = "./folder/file.txt"
        result = PathFormatter.normalize(path, style="unix")
        assert "folder/file.txt" in result


class TestURLFormatter:
    """Tests for URLFormatter class."""

    def test_normalize_url_without_scheme(self):
        """Test normalization of URL without scheme."""
        url = "example.com/path"
        result = URLFormatter.normalize(url)
        assert result.startswith("https://")
        assert "example.com/path" in result

    def test_normalize_url_with_http(self):
        """Test normalization of HTTP URL."""
        url = "http://example.com/path"
        result = URLFormatter.normalize(url, scheme="https")
        assert result.startswith("https://")
        assert "example.com/path" in result

    def test_normalize_url_add_www(self):
        """Test adding www prefix."""
        url = "https://example.com/path"
        result = URLFormatter.normalize(url, add_www=True)
        assert "www.example.com" in result

    def test_normalize_url_remove_www(self):
        """Test removing www prefix."""
        url = "https://www.example.com/path"
        result = URLFormatter.normalize(url, remove_www=True)
        assert "www." not in result
        assert "example.com" in result

    def test_normalize_url_trailing_slash_add(self):
        """Test adding trailing slash."""
        url = "https://example.com/path"
        result = URLFormatter.normalize(url, trailing_slash=True)
        assert result.endswith("/")

    def test_normalize_url_trailing_slash_remove(self):
        """Test removing trailing slash."""
        url = "https://example.com/path/"
        result = URLFormatter.normalize(url, trailing_slash=False)
        assert not result.endswith("/")

        root_url = "https://example.com/"
        assert URLFormatter.normalize(root_url, trailing_slash=False) == "https://example.com"

    def test_normalize_url_trailing_slash_file(self):
        """Test that trailing slash is not added to files."""
        url = "https://example.com/file.pdf"
        result = URLFormatter.normalize(url, trailing_slash=True)
        assert not result.endswith("/")

    def test_normalize_url_lowercase(self):
        """Test lowercasing domain."""
        url = "https://EXAMPLE.COM/Path"
        result = URLFormatter.normalize(url, lowercase=True)
        assert "example.com" in result

    def test_normalize_url_remove_fragment(self):
        """Test removing fragment."""
        url = "https://example.com/path#section"
        result = URLFormatter.normalize(url, remove_fragment=True)
        assert "#" not in result

    def test_normalize_url_remove_query(self):
        """Test removing query string."""
        url = "https://example.com/path?key=value"
        result = URLFormatter.normalize(url, remove_query=True)
        assert "?" not in result

    def test_normalize_url_sort_query(self):
        """Test sorting query parameters."""
        url = "https://example.com/path?z=1&a=2&m=3"
        result = URLFormatter.normalize(url, sort_query=True)
        query_start = result.index("?")
        query = result[query_start + 1 :]
        params = query.split("&")
        assert params == sorted(params)

    def test_add_scheme_missing(self):
        """Test adding scheme when missing."""
        url = "example.com"
        assert URLFormatter.add_scheme(url) == "https://example.com"
        assert URLFormatter.add_scheme(url, scheme="http") == "http://example.com"

    def test_add_scheme_existing(self):
        """Test adding scheme when already present."""
        url = "https://example.com"
        assert URLFormatter.add_scheme(url) == "https://example.com"

    def test_remove_scheme(self):
        """Test removing scheme."""
        url = "https://example.com/path"
        assert URLFormatter.remove_scheme(url) == "example.com/path"

    def test_ensure_trailing_slash(self):
        """Test ensuring trailing slash."""
        url = "https://example.com/path"
        assert URLFormatter.ensure_trailing_slash(url).endswith("/")

    def test_remove_trailing_slash(self):
        """Test removing trailing slash."""
        url = "https://example.com/path/"
        assert not URLFormatter.remove_trailing_slash(url).endswith("/")

    def test_get_domain_with_subdomain(self):
        """Test extracting domain with subdomain."""
        url = "https://www.example.com/path"
        assert URLFormatter.get_domain(url, include_subdomain=True) == "www.example.com"

    def test_get_domain_without_subdomain(self):
        """Test extracting domain without subdomain."""
        url = "https://www.example.com/path"
        assert URLFormatter.get_domain(url, include_subdomain=False) == "example.com"

    def test_get_domain_no_www(self):
        """Test extracting domain when no www."""
        url = "https://api.example.com/path"
        assert URLFormatter.get_domain(url, include_subdomain=False) == "example.com"

    def test_is_valid_url(self):
        """Test URL validation."""
        assert URLFormatter.is_valid("https://example.com")
        assert URLFormatter.is_valid("example.com")
        assert URLFormatter.is_valid("http://www.example.com/path")
        assert URLFormatter.is_valid("http://localhost:8000/test")

        assert not URLFormatter.is_valid("")
        assert not URLFormatter.is_valid(None)
        assert not URLFormatter.is_valid("not a url")
        assert not URLFormatter.is_valid("justword")

    def test_normalize_empty_url(self):
        """Test normalization of empty/None URLs."""
        assert URLFormatter.normalize("") == ""
        assert URLFormatter.normalize(None) == ""


class TestConvenienceFunctions:
    """Tests for convenience functions."""

    def test_format_path(self):
        """Test format_path convenience function."""
        path = "D://folder\\file.txt"
        assert format_path(path, style="unix") == "D:/folder/file.txt"

    def test_format_url(self):
        """Test format_url convenience function."""
        url = "example.com/path"
        assert format_url(url).startswith("https://")
        assert format_url(url, trailing_slash=True).endswith("/")


class TestRealWorldScenarios:
    """Tests for real-world usage scenarios."""

    def test_path_standardization_for_file_operations(self):
        """Test that different path formats standardize identically."""
        paths = [
            "D:\\project\\src\\file.py",
            "D:/project/src/file.py",
            "D://project\\src//file.py",
        ]
        results = [PathFormatter.normalize(p, style="unix") for p in paths]
        assert len(set(results)) == 1
        assert results[0] == "D:/project/src/file.py"

    def test_url_standardization_for_web_scraping(self):
        """Test URL standardization for web scraping scenarios."""
        urls = [
            "example.com",
            "http://example.com",
            "https://example.com/",
            "HTTPS://EXAMPLE.COM",
        ]
        results = [
            URLFormatter.normalize(u, scheme="https", trailing_slash=False, remove_www=True)
            for u in urls
        ]
        assert set(results) == {"https://example.com"}

    def test_bidirectional_path_conversion(self):
        """Test converting path back and forth."""
        original = "D:/project/src/file.py"
        windows = PathFormatter.to_windows(original)
        back_to_unix = PathFormatter.to_unix(windows)
        assert back_to_unix == original

    def test_bidirectional_url_conversion(self):
        """Test converting URL with different options."""
        original = "https://example.com/path"
        with_www = URLFormatter.normalize(original, add_www=True)
        assert "www." in with_www
        without_www = URLFormatter.normalize(with_www, remove_www=True)
        assert "www." not in without_www
        assert "example.com" in without_www

    def test_path_uri_roundtrip(self):
        """Test converting path to URI and back."""
        if os.name == "nt":
            original = "C:\\Users\\test\\file.txt"
        else:
            original = "/home/test/file.txt"

        uri = PathFormatter.to_uri(original)
        assert uri.startswith("file://")
        back_to_path = PathFormatter.from_uri(uri)
        assert PathFormatter.normalize(original) == PathFormatter.normalize(back_to_path)


class TestOpenInFileExplorer:
    """Tests for cross-platform open_in_file_explorer helper."""

    def test_missing_path_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            open_in_file_explorer(str(tmp_path / "does_not_exist"))

    def test_windows_uses_startfile(self, tmp_path, monkeypatch):
        mock_startfile = MagicMock()
        monkeypatch.setattr("sys.platform", "win32")
        monkeypatch.setattr("os.startfile", mock_startfile, raising=False)
        open_in_file_explorer(str(tmp_path))
        mock_startfile.assert_called_once_with(str(tmp_path.resolve()))

    def test_macos_uses_open(self, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr("sys.platform", "darwin")
        monkeypatch.setattr("subprocess.Popen", lambda cmd: calls.append(cmd))
        open_in_file_explorer(str(tmp_path))
        assert calls == [["open", str(tmp_path.resolve())]]

    def test_linux_uses_xdg_open(self, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr("sys.platform", "linux")
        monkeypatch.setattr("shutil.which", lambda cmd: "/usr/bin/xdg-open" if cmd == "xdg-open" else None)
        monkeypatch.setattr("subprocess.Popen", lambda cmd: calls.append(cmd))
        open_in_file_explorer(str(tmp_path))
        assert calls == [["/usr/bin/xdg-open", str(tmp_path.resolve())]]
