"""Quick standalone runner script for Sitemap Image Downloader."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure repo root is importable when invoked directly
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from automation.sitemap_image_downloader import SitemapImageDownloader, setup_logging


def main() -> int:
    """Run the sitemap image downloader interactively from CLI."""
    setup_logging()
    print("=" * 80)
    print("SITEMAP IMAGE DOWNLOADER")
    print("=" * 80)
    print()

    if len(sys.argv) > 1:
        domain = sys.argv[1]
    else:
        domain = input("Enter website domain (e.g., https://example.com): ").strip()

    if not domain:
        print("Error: Domain is required")
        return 1

    if not domain.startswith(("http://", "https://")):
        domain = "https://" + domain

    print(f"\nTarget Domain: {domain}\n")

    try:
        downloader = SitemapImageDownloader(domain)
        downloader.run_download_workflow()
        return 0
    except KeyboardInterrupt:
        print("\n\nDownload cancelled by user.")
        return 0
    except Exception as e:
        print(f"\n\nError: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
