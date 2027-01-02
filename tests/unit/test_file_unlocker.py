"""Unit tests for multi-format FileUnlocker (PDF, Office, ZIP, 7z)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import msoffcrypto
import py7zr
import pyzipper
from pypdf import PdfReader, PdfWriter

from utils.file_unlocker import unlock_files


def _make_pdf(path: Path, password: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    if password:
        writer.encrypt(password)
    with path.open("wb") as f:
        writer.write(f)
    return path


def _make_encrypted_zip(path: Path, password: str, files: dict[str, bytes]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pyzipper.AESZipFile(
        path, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES
    ) as zf:
        zf.setpassword(password.encode("utf-8"))
        for name, data in files.items():
            zf.writestr(name, data)
    return path


def _make_encrypted_7z(path: Path, password: str, files: dict[str, bytes]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = path.parent / f".stage_{path.stem}"
    stage.mkdir(exist_ok=True)
    try:
        with py7zr.SevenZipFile(path, "w", password=password) as archive:
            for name, data in files.items():
                fp = stage / name
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_bytes(data)
                archive.write(str(fp), arcname=name)
    finally:
        for p in sorted(stage.rglob("*"), reverse=True):
            if p.is_file():
                p.unlink()
            elif p.is_dir():
                p.rmdir()
        if stage.exists():
            stage.rmdir()
    return path


def _make_encrypted_docx(path: Path, password: str) -> Path:
    """Create a minimal OOXML .docx (>=4KB for OLE2 sectors) and encrypt via msoffcrypto."""
    path.parent.mkdir(parents=True, exist_ok=True)
    plain_buf = io.BytesIO()
    with zipfile.ZipFile(plain_buf, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        zf.writestr("_rels/.rels", b"<Relationships/>")
        zf.writestr("word/document.xml", b"<w:document>" + b"hello " * 1000 + b"</w:document>")
    plain_buf.seek(0)

    ooxml = msoffcrypto.OfficeFile(plain_buf)
    with path.open("wb") as out_f:
        ooxml.encrypt(password, out_f)
    return path


def test_zip_check_only_repack_and_extract(tmp_path: Path):
    zpath = _make_encrypted_zip(
        tmp_path / "bundle.zip",
        password="ZipPass2024!",
        files={"hello.txt": b"hello world", "sub/note.txt": b"nested"},
    )

    # 1. Print password only (check_only)
    r_check = unlock_files(
        target_path=str(zpath),
        passwords=["wrong", "ZipPass2024!"],
        check_only=True,
    )
    assert r_check.unlocked_count == 1
    assert r_check.entries[0].password == "ZipPass2024!"
    assert r_check.entries[0].output_path is None

    # 2. Re-pack as unencrypted .zip
    r_repack = unlock_files(
        target_path=str(zpath),
        passwords=["ZipPass2024!"],
        output_subfolder="unlocked",
        extract_archives=False,
    )
    assert r_repack.unlocked_count == 1
    repacked = Path(r_repack.entries[0].output_path)
    assert repacked.exists() and repacked.suffix == ".zip"
    with zipfile.ZipFile(repacked, "r") as zf:
        assert zf.read("hello.txt") == b"hello world"
        assert zf.read("sub/note.txt") == b"nested"

    # 3. Extract on decrypt + move original to originals/
    r_ext = unlock_files(
        target_path=str(zpath),
        passwords=["ZipPass2024!"],
        output_subfolder="extracted",
        original_subfolder="originals",
        extract_archives=True,
    )
    assert r_ext.unlocked_count == 1
    assert r_ext.entries[0].extracted is True
    ext_dir = Path(r_ext.entries[0].output_path)
    assert (ext_dir / "hello.txt").read_bytes() == b"hello world"
    assert (ext_dir / "sub" / "note.txt").read_bytes() == b"nested"
    assert (tmp_path / "originals" / "bundle.zip").exists()


def test_7z_extract_and_repack(tmp_path: Path):
    archive = _make_encrypted_7z(
        tmp_path / "backup.7z",
        password="SevenZipSecret",
        files={"data.txt": b"7z payload"},
    )

    # Re-pack as unencrypted .7z
    r_repack = unlock_files(
        target_path=str(archive),
        passwords=["nope", "SevenZipSecret"],
        output_subfolder="unlocked",
        extract_archives=False,
    )
    assert r_repack.unlocked_count == 1
    repacked = Path(r_repack.entries[0].output_path)
    with py7zr.SevenZipFile(repacked, mode="r") as out_7z:
        assert not out_7z.needs_password()

    # Extract on decrypt
    r_ext = unlock_files(
        target_path=str(archive),
        passwords=["SevenZipSecret"],
        output_subfolder="extracted",
        extract_archives=True,
    )
    assert r_ext.unlocked_count == 1
    assert r_ext.entries[0].extracted is True
    assert (Path(r_ext.entries[0].output_path) / "data.txt").read_bytes() == b"7z payload"


def test_office_docx_decrypt(tmp_path: Path):
    doc_path = _make_encrypted_docx(tmp_path / "memo.docx", password="WordPass99")

    report = unlock_files(
        target_path=str(doc_path),
        passwords=["wrong", "WordPass99"],
        output_subfolder="unlocked",
    )
    assert report.unlocked_count == 1
    assert report.entries[0].file_format == "office"
    assert report.entries[0].password == "WordPass99"

    unlocked_doc = Path(report.entries[0].output_path)
    assert unlocked_doc.exists()
    with zipfile.ZipFile(unlocked_doc, "r") as zf:
        assert zf.read("word/document.xml").startswith(b"<w:document>hello ")


def test_mixed_directory_batch_and_format_filter(tmp_path: Path):
    src = tmp_path / "mixed"
    _make_pdf(src / "a.pdf", password="P1")
    _make_encrypted_docx(src / "b.docx", password="P2")
    _make_encrypted_zip(src / "c.zip", password="P3", files={"x.txt": b"hi"})

    # Filter only archives
    r_arch = unlock_files(
        target_path=str(src),
        passwords=["P1", "P2", "P3"],
        formats="archives",
        check_only=True,
    )
    assert len(r_arch.entries) == 1
    assert r_arch.entries[0].file_format == "zip"
    assert r_arch.unlocked_count == 1

    # All supported formats
    r_all = unlock_files(
        target_path=str(src),
        passwords=["P1", "P2", "P3", "UnusedPw"],
        formats="all",
        output_subfolder="unlocked",
        extract_archives=True,
    )
    assert len(r_all.entries) == 3
    assert r_all.unlocked_count == 3
    assert r_all.unused_passwords == ["UnusedPw"]
    assert not PdfReader(str(src / "unlocked" / "a.pdf")).is_encrypted
    assert (src / "unlocked" / "c" / "x.txt").read_bytes() == b"hi"


def test_pem_and_pkcs12_decrypt(tmp_path: Path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    pem_path = tmp_path / "server.key"
    pem_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.BestAvailableEncryption(b"KeySecret1"),
        )
    )
    r_pem = unlock_files(
        target_path=str(pem_path),
        passwords=["bad", "KeySecret1"],
        formats="certs",
        output_subfolder="unlocked",
    )
    assert r_pem.unlocked_count == 1
    assert r_pem.entries[0].file_format == "pem"
    unlocked_pem = Path(r_pem.entries[0].output_path)
    loaded_key = serialization.load_pem_private_key(unlocked_pem.read_bytes(), password=None)
    assert loaded_key is not None

    p12_path = tmp_path / "bundle.p12"
    p12_path.write_bytes(
        pkcs12.serialize_key_and_certificates(
            name=b"test",
            key=key,
            cert=None,
            cas=None,
            encryption_algorithm=serialization.BestAvailableEncryption(b"P12Secret!"),
        )
    )
    r_p12 = unlock_files(
        target_path=str(p12_path),
        passwords=["P12Secret!"],
        formats="certs",
        output_subfolder="unlocked",
    )
    assert r_p12.unlocked_count == 1
    assert r_p12.entries[0].file_format == "pkcs12"
    unlocked_p12 = Path(r_p12.entries[0].output_path)
    loaded_p12_key, _, _ = pkcs12.load_key_and_certificates(unlocked_p12.read_bytes(), None)
    assert loaded_p12_key is not None


def test_rar_handler_with_mocked_cli(tmp_path: Path, monkeypatch):
    from types import SimpleNamespace
    from core.unlocker import RarFormatHandler

    rar_path = tmp_path / "archive.rar"
    rar_path.write_bytes(b"Rar!\x1a\x07\x00dummy")

    monkeypatch.setitem(__import__("sys").modules, "rarfile", None)
    monkeypatch.setattr(RarFormatHandler, "_find_cli", staticmethod(lambda: ("7z", "/usr/bin/7z")))

    def fake_run(cmd, **kwargs):
        pw_input = kwargs.get("input", "")
        assert not any("RarSecret" in arg for arg in cmd), f"Password leaked in argv: {cmd}"
        if "t" in cmd and pw_input == "RarSecret\n":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if "t" in cmd:
            return SimpleNamespace(returncode=2, stdout="", stderr="")
        if "l" in cmd and "-slt" in cmd and pw_input == "RarSecret\n":
            listing = (
                "Listing archive: archive.rar\n\n"
                "----------\n"
                "Path = inside.txt\n"
                "Folder = -\n"
                "Size = 6\n"
                "Attributes = A -rw-r--r--\n"
                "Symbolic Link =\n"
                "Hard Link =\n"
            )
            return SimpleNamespace(returncode=0, stdout=listing, stderr="")
        if "x" in cmd and pw_input == "RarSecret\n":
            out_arg = [c for c in cmd if c.startswith("-o")][0][2:]
            (Path(out_arg) / "inside.txt").write_text("rar-ok", encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="")

    monkeypatch.setattr("subprocess.run", fake_run)

    r_check = unlock_files(
        target_path=str(rar_path),
        passwords=["wrong", "RarSecret"],
        formats="rar",
        check_only=True,
    )
    assert r_check.unlocked_count == 1
    assert r_check.entries[0].password == "RarSecret"

    r_ext = unlock_files(
        target_path=str(rar_path),
        passwords=["RarSecret"],
        formats="rar",
        output_subfolder="extracted",
        extract_archives=True,
    )
    assert r_ext.unlocked_count == 1
    assert r_ext.entries[0].extracted is True
    assert (Path(r_ext.entries[0].output_path) / "inside.txt").read_text(encoding="utf-8") == "rar-ok"


def test_batch_does_not_skip_when_ancestor_matches_subfolder(tmp_path: Path):
    target = tmp_path / "unlocked" / "files"
    _make_pdf(target / "doc.pdf", password="AncestorPass")

    report = unlock_files(
        target_path=str(target),
        passwords=["AncestorPass"],
        formats="pdf",
        output_subfolder="unlocked",
        recursive=True,
    )
    assert report.unlocked_count == 1
    assert (target / "unlocked" / "doc.pdf").exists()
