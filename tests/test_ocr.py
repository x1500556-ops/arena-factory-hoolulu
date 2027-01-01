import struct
import zlib
from pathlib import Path

from factory import ocr


def _make_png(path: Path, width: int = 8, height: int = 6) -> None:
    def chunk(tag: bytes, payload: bytes) -> bytes:
        blob = tag + payload
        return struct.pack(">I", len(payload)) + blob + struct.pack(">I", zlib.crc32(blob))

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    idat = zlib.compress(raw)
    path.write_bytes(sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b""))


def test_png_size_parsing(tmp_path):
    png = tmp_path / "shot.png"
    _make_png(png, 32, 24)
    width, height = ocr._image_size(png)
    assert (width, height) == (32, 24)


def test_scan_image_reports_honest_status(tmp_path):
    png = tmp_path / "scan.png"
    _make_png(png)
    result = ocr.scan_image(png)
    # This host has no tesseract: expect unavailable (or sidecar when a sibling exists).
    assert result.status in {"ocr", "unavailable", "sidecar"}
    if result.status == "unavailable":
        assert "tesseract" in result.detail.lower()


def test_sidecar_fallback_ingested(tmp_path):
    png = tmp_path / "receipt.png"
    _make_png(png)
    (tmp_path / "receipt.txt").write_text("TOTAL $42.00 — kamaaina discount applied\n")
    result = ocr.scan_image(png)
    if not ocr.tesseract_available():
        assert result.status == "sidecar"
        assert "$42.00" in result.text


def test_scan_inbox_writes_outbox(tmp_path):
    inbox = tmp_path / "inbox"
    outbox = tmp_path / "outbox"
    inbox.mkdir()
    _make_png(inbox / "a.png")
    (inbox / "notes.md").write_text("meeting notes from granola export\n")
    results = ocr.scan_inbox(inbox, outbox)
    assert (outbox / "a.ocr.json").exists()
    assert (outbox / "notes.md.ocr.json").exists()
    assert len(results) == 2


def test_missing_file_is_error(tmp_path):
    result = ocr.scan_image(tmp_path / "nope.png")
    assert result.status == "error"
