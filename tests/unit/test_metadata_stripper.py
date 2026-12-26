"""Unit tests for utils.metadata_stripper edge cases."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin

from utils.metadata_stripper import inspect_metadata, strip_metadata


def test_strip_metadata_preserves_palette_png_colors_and_drops_text(tmp_path: Path):
    src = tmp_path / "palette.png"
    img = Image.new("RGB", (4, 4), color=(255, 0, 0)).convert("P")
    pnginfo = PngImagePlugin.PngInfo()
    pnginfo.add_text("Author", "Secret Author")
    img.save(src, format="PNG", pnginfo=pnginfo)

    assert "Author" in inspect_metadata(str(src))["info_keys"]

    cleaned = strip_metadata(str(src))
    with Image.open(cleaned) as out:
        assert out.mode == "P"
        assert out.convert("RGB").getpixel((0, 0)) == (255, 0, 0)
    assert "Author" not in inspect_metadata(cleaned)["info_keys"]


def test_strip_metadata_preserves_palette_png_transparency(tmp_path: Path):
    src = tmp_path / "palette_alpha.png"
    rgba = Image.new("RGBA", (4, 4), color=(0, 128, 255, 255))
    rgba.putpixel((0, 0), (0, 0, 0, 0))
    # Quantize to palette mode with transparency info
    pal = rgba.convert("P", palette=Image.Palette.ADAPTIVE)
    pal.info["transparency"] = pal.getpixel((0, 0))
    pal.save(src, format="PNG", transparency=pal.info["transparency"])

    cleaned = strip_metadata(str(src))
    with Image.open(cleaned) as out:
        assert out.mode == "RGBA"
        assert out.getpixel((0, 0))[3] == 0
        r, g, b, a = out.getpixel((2, 2))
        assert a == 255
        assert (r, g, b) == (0, 128, 255)


def test_strip_metadata_converts_non_rgb_palette_for_jpeg(tmp_path: Path):
    src = tmp_path / "pal.jpg"
    img = Image.new("RGB", (8, 8), color=(10, 200, 30))
    exif = img.getexif()
    exif[271] = "CameraCorp"
    img.save(src, format="JPEG", exif=exif)

    cleaned = strip_metadata(str(src))
    assert inspect_metadata(cleaned)["exif"] == {}


def test_inspect_metadata_errors(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        inspect_metadata(str(tmp_path / "missing.png"))

    unsupported = tmp_path / "notes.txt"
    unsupported.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file type"):
        inspect_metadata(str(unsupported))
