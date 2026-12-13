"""
Formatter utility module for standardizing file paths and URLs.

This module provides comprehensive formatting utilities for:
- File paths (Windows, Unix/POSIX, mixed, and UNC styles)
- URLs (with various protocols and formats)
"""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal, Optional
from urllib.parse import unquote, urlparse, urlunparse


_DRIVE_ONLY_RE = re.compile(r"^[A-Za-z]:$")
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")


class PathFormatter:
    """
    Handles standardization of file paths across different formats.

    Supports conversion between:
    - Windows paths (D:\\folder\\file.txt)
    - Unix paths (D:/folder/file.txt)
    - Mixed paths (D://folder\\file.txt)
    - UNC paths (\\\\server\\share)
    """

    @staticmethod
    def _is_unc(path_str: str) -> bool:
        """Return True if path_str starts with a UNC prefix (\\\\server or //server)."""
        return (
            (path_str.startswith("\\\\") and len(path_str) > 2 and path_str[2] not in ("\\", "/"))
            or (path_str.startswith("//") and len(path_str) > 2 and path_str[2] not in ("\\", "/"))
        )

    @staticmethod
    def _parse_parts_cross_platform(cleaned: str) -> tuple[str, list[str], bool]:
        """Parse a path string into (prefix, segments, is_absolute) across OSes.

        Handles Windows drive letters, UNC paths, mixed forward/backslashes,
        and POSIX paths identically regardless of host OS.
        """
        if PathFormatter._is_unc(cleaned):
            # Normalize UNC prefix separately so leading double separator is preserved
            rest = cleaned[2:]
            segments = [p for p in re.split(r"[/\\]+", rest) if p and p != "."]
            return ("UNC", segments, True)

        if _DRIVE_PREFIX_RE.match(cleaned):
            drive = cleaned[:2]
            rest = cleaned[2:]
            is_abs = rest.startswith(("/", "\\")) or rest == ""
            segments = [p for p in re.split(r"[/\\]+", rest) if p and p != "."]
            return (drive, segments, is_abs)

        is_abs = cleaned.startswith(("/", "\\"))
        segments = [p for p in re.split(r"[/\\]+", cleaned) if p and p != "."]
        return ("", segments, is_abs)

    @staticmethod
    def _format_parts(prefix: str, segments: list[str], is_abs: bool, target_style: str) -> str:
        """Format parsed path components into the requested style."""
        sep = "\\" if target_style == "windows" else "/"

        if prefix == "UNC":
            if not segments:
                return sep * 2
            return (sep * 2) + sep.join(segments)

        if prefix:  # Windows drive letter like "D:"
            if not segments:
                return prefix + sep
            if is_abs:
                return prefix + sep + sep.join(segments)
            return prefix + sep.join(segments)

        if is_abs:
            return sep + sep.join(segments)
        return sep.join(segments) if segments else "."

    @staticmethod
    def normalize(
        path: Optional[str],
        style: Literal["auto", "windows", "unix", "posix"] = "auto",
        resolve: bool = False,
        expand_vars: bool = False,
        expand_user: bool = False,
    ) -> str:
        """
        Normalize a path to a standard format.

        Args:
            path: The path to normalize
            style: Output style - "auto" (OS-dependent), "windows", "unix"/"posix"
            resolve: If True, resolve to absolute path
            expand_vars: If True, expand environment variables
            expand_user: If True, expand ~ to user home directory

        Returns:
            Normalized path string
        """
        if not path or not isinstance(path, str):
            return ""

        # Strip surrounding whitespace and matching quotes
        cleaned = path.strip()
        if len(cleaned) >= 2:
            if (cleaned[0] == '"' and cleaned[-1] == '"') or (
                cleaned[0] == "'" and cleaned[-1] == "'"
            ):
                cleaned = cleaned[1:-1]

        if not cleaned:
            return ""

        # Expand variables and user paths if requested
        if expand_vars:
            cleaned = os.path.expandvars(cleaned)
        if expand_user:
            cleaned = os.path.expanduser(cleaned)

        # Determine target separator style
        if style == "windows":
            target_style = "windows"
        elif style in ("unix", "posix"):
            target_style = "unix"
        else:
            target_style = "windows" if os.name == "nt" else "unix"

        # Handle bare drive letter edge case (e.g., "C:" -> "C:\\" or "C:/")
        if _DRIVE_ONLY_RE.match(cleaned):
            sep = "\\" if target_style == "windows" else "/"
            return cleaned + sep

        # Resolve against host filesystem if requested
        if resolve:
            try:
                path_obj = Path(cleaned)
                try:
                    path_obj = path_obj.resolve()
                except Exception:
                    path_obj = path_obj.absolute()
                cleaned = str(path_obj)
            except Exception:
                pass

        # Use cross-platform parser so Windows/UNC/mixed paths normalize reliably on Linux/macOS too
        try:
            prefix, segments, is_abs = PathFormatter._parse_parts_cross_platform(cleaned)
            return PathFormatter._format_parts(prefix, segments, is_abs, target_style)
        except Exception:
            try:
                path_obj = Path(cleaned)
                if target_style == "windows":
                    return str(PureWindowsPath(path_obj))
                return str(PurePosixPath(path_obj))
            except Exception:
                sep = "\\" if target_style == "windows" else "/"
                return re.sub(r"[/\\]+", sep, cleaned)

    @staticmethod
    def to_windows(path: str, resolve: bool = False) -> str:
        """Convert any path format to Windows style (backslashes)."""
        return PathFormatter.normalize(path, style="windows", resolve=resolve)

    @staticmethod
    def to_unix(path: str, resolve: bool = False) -> str:
        """Convert any path format to Unix/POSIX style (forward slashes)."""
        return PathFormatter.normalize(path, style="unix", resolve=resolve)

    @staticmethod
    def to_uri(path: str) -> str:
        """Convert a file path to a file:// URI."""
        try:
            path_obj = Path(path).resolve()
            return path_obj.as_uri()
        except Exception:
            normalized = PathFormatter.to_unix(path, resolve=True)
            if not normalized.startswith("/"):
                normalized = "/" + normalized
            return "file://" + normalized

    @staticmethod
    def from_uri(uri: str) -> str:
        """Convert a file:// URI to a regular file path."""
        if not uri or not isinstance(uri, str) or not uri.startswith("file://"):
            return uri or ""

        # Remove file:// prefix
        path = uri[7:]

        # Handle localhost
        if path.startswith("localhost/"):
            path = path[9:]

        # Decode URL encoding
        path = unquote(path)

        # Strip leading slash before Windows drive letters (e.g., "/C:/Users/..." -> "C:/Users/...")
        if re.match(r"^/[A-Za-z]:[/\\]", path):
            path = path[1:]

        # Normalize to OS-appropriate format
        return PathFormatter.normalize(path, style="auto")


class URLFormatter:
    """
    Handles standardization of URLs in various formats.

    Supports:
    - Protocol normalization (http, https)
    - www prefix handling
    - Trailing slash normalization
    - Query string and fragment handling
    """

    @staticmethod
    def normalize(
        url: Optional[str],
        scheme: Optional[Literal["http", "https", "auto"]] = "auto",
        add_www: Optional[bool] = None,
        remove_www: Optional[bool] = None,
        trailing_slash: Optional[bool] = None,
        lowercase: bool = True,
        remove_fragment: bool = False,
        remove_query: bool = False,
        sort_query: bool = False,
    ) -> str:
        """
        Normalize a URL to a standard format.

        Args:
            url: The URL to normalize
            scheme: Force scheme - "http", "https", or "auto" to keep existing
            add_www: If True, ensure www. prefix is present
            remove_www: If True, remove www. prefix
            trailing_slash: If True, add trailing slash; if False, remove it
            lowercase: If True, convert domain to lowercase
            remove_fragment: If True, remove fragment (#...)
            remove_query: If True, remove query string (?...)
            sort_query: If True, sort query parameters alphabetically

        Returns:
            Normalized URL string
        """
        if not url or not isinstance(url, str):
            return ""

        url = url.strip()
        if not url:
            return ""

        # Add scheme if missing
        if not _SCHEME_RE.match(url):
            url = "https://" + url

        # Parse URL
        parsed = urlparse(url)

        # Handle scheme
        if scheme == "http":
            new_scheme = "http"
        elif scheme == "https":
            new_scheme = "https"
        else:  # auto
            new_scheme = parsed.scheme or "https"

        # Handle domain
        domain = parsed.netloc or parsed.path.split("/")[0]

        # Lowercase domain if requested
        if lowercase:
            domain = domain.lower()

        # Handle www prefix
        if remove_www and domain.startswith("www."):
            domain = domain[4:]
        elif add_www and not domain.startswith("www."):
            domain = "www." + domain

        # Handle path (collapse accidental duplicate slashes)
        path = re.sub(r"/+", "/", parsed.path) if parsed.path else ""
        if not path or path == domain:
            path = "" if trailing_slash is False else "/"

        # Handle trailing slash
        if trailing_slash is not None:
            if trailing_slash and not path.endswith("/"):
                # Don't add trailing slash if path has file extension
                if "." not in path.split("/")[-1]:
                    path = path + "/"
            elif not trailing_slash and path.endswith("/"):
                path = path.rstrip("/")

        # Handle query string
        query = parsed.query
        if remove_query:
            query = ""
        elif sort_query and query:
            params = query.split("&")
            params.sort()
            query = "&".join(params)

        # Handle fragment
        fragment = parsed.fragment
        if remove_fragment:
            fragment = ""

        return urlunparse(
            (
                new_scheme,
                domain,
                path,
                parsed.params,
                query,
                fragment,
            )
        )

    @staticmethod
    def add_scheme(url: str, scheme: str = "https") -> str:
        """Add scheme to URL if missing."""
        if not _SCHEME_RE.match(url):
            return f"{scheme}://{url}"
        return url

    @staticmethod
    def remove_scheme(url: str) -> str:
        """Remove scheme from URL."""
        return _SCHEME_RE.sub("", url)

    @staticmethod
    def ensure_trailing_slash(url: str) -> str:
        """Ensure URL has trailing slash (unless it's a file)."""
        return URLFormatter.normalize(url, trailing_slash=True)

    @staticmethod
    def remove_trailing_slash(url: str) -> str:
        """Remove trailing slash from URL."""
        return URLFormatter.normalize(url, trailing_slash=False)

    @staticmethod
    def get_domain(url: str, include_subdomain: bool = True) -> str:
        """Extract domain from URL."""
        if not url or not isinstance(url, str):
            return ""
        if not _SCHEME_RE.match(url):
            url = "https://" + url

        parsed = urlparse(url)
        domain = parsed.netloc

        if not include_subdomain:
            if domain.startswith("www."):
                domain = domain[4:]
            parts = domain.split(".")
            if len(parts) > 2:
                domain = ".".join(parts[-2:])

        return domain

    @staticmethod
    def is_valid(url: Optional[str]) -> bool:
        """Check if a URL is valid."""
        if not url or not isinstance(url, str):
            return False

        candidate = url.strip()
        if not candidate or any(ch.isspace() for ch in candidate):
            return False

        try:
            if not _SCHEME_RE.match(candidate):
                candidate = "https://" + candidate

            result = urlparse(candidate)
            if not result.scheme or not result.netloc:
                return False

            host = result.hostname
            if not host:
                return False

            # Require either localhost, an IPv6/IPv4 address, or a dot-separated domain
            if host == "localhost" or ":" in host:
                return True
            if "." not in host or host.startswith(".") or host.endswith("."):
                return False
            return True
        except Exception:
            return False


def format_path(path: str, style: str = "auto", resolve: bool = False) -> str:
    """Quick path formatting function."""
    return PathFormatter.normalize(path, style=style, resolve=resolve)


def format_url(
    url: str,
    scheme: str = "auto",
    trailing_slash: Optional[bool] = None,
) -> str:
    """Quick URL formatting function."""
    return URLFormatter.normalize(url, scheme=scheme, trailing_slash=trailing_slash)
