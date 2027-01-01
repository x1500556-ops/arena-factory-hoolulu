"""OCR scanning — vision808-style inbox processor, offline-first.

Mirrors the `vision808-local-ocr` MCP module Xavier runs on Termux:
watch an inbox, produce text + a JSON sidecar per scan, drop results in
an outbox. When a real OCR engine (tesseract) is installed it is used;
otherwise the module never pretends — it reports `unavailable` and, when
a human or Gemini vision endpoint has already transcribed the image next
to a sidecar `.txt`/`.md`, it ingests that instead.

    python -m factory ocr scan.jpg scan2.png
    python -m factory ocr --inbox ./scans --outbox ./vision-out
"""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
SIDECAR_SUFFIXES = (".txt", ".md")


@dataclass
class OcrResult:
    path: str
    status: str  # ocr | sidecar | unavailable | error
    text: str
    engine: str
    detail: str = ""
    width: int | None = None
    height: int | None = None

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def ocr_engine_note() -> str:
    if tesseract_available():
        return "tesseract"
    return "unavailable (install tesseract-ocr, or set GEMINI_API_KEY and route through the vision bridge — see docs/ARCHITECTURE.md)"


def _image_size(path: Path) -> tuple[int | None, int | None]:
    try:
        with path.open("rb") as fh:
            head = fh.read(64 * 1024)
        if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24:
            width, height = struct.unpack(">II", head[16:24])
            return int(width), int(height)
        if head.startswith(b"\xff\xd8"):
            offset = 2
            while offset + 9 < len(head):
                if head[offset] != 0xFF:
                    offset += 1
                    continue
                marker = head[offset + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                    height, width = struct.unpack(">HH", head[offset + 5 : offset + 9])
                    return int(width), int(height)
                seg_len = struct.unpack(">H", head[offset + 2 : offset + 4])[0]
                offset += 2 + seg_len
        if head.startswith(b"BM") and len(head) >= 26:
            width, height = struct.unpack("<ii", head[18:26])
            return abs(int(width)), abs(int(height))
    except OSError:
        pass
    return None, None


def _sidecar_text(path: Path) -> str | None:
    for suffix in SIDECAR_SUFFIXES:
        candidate = path.with_suffix(suffix)
        if candidate.exists():
            return candidate.read_text(encoding="utf-8", errors="ignore")
    return None


def scan_image(path: str | Path) -> OcrResult:
    image = Path(path)
    if not image.exists():
        return OcrResult(str(image), "error", "", "none", f"file not found: {image}")
    if image.suffix.lower() not in IMAGE_SUFFIXES:
        return OcrResult(str(image), "error", "", "none", f"not a supported image type: {image.suffix}")

    width, height = _image_size(image)

    if tesseract_available():
        try:
            proc = subprocess.run(
                ["tesseract", str(image), "stdout", "--dpi", "300"],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if proc.returncode == 0:
                return OcrResult(str(image), "ocr", proc.stdout.strip(), "tesseract",
                                 width=width, height=height)
            engine_error = proc.stderr.strip()[:300]
        except subprocess.TimeoutExpired:
            engine_error = "tesseract timed out after 120s"
        except OSError as exc:
            engine_error = str(exc)
    else:
        engine_error = "tesseract not installed on this host"

    sidecar = _sidecar_text(image)
    if sidecar is not None:
        return OcrResult(str(image), "sidecar", sidecar.strip(), "sidecar-text",
                         f"{engine_error}; ingested sibling .txt/.md instead",
                         width=width, height=height)
    return OcrResult(str(image), "unavailable", "", "none",
                     f"{engine_error}; no sibling .txt/.md sidecar found. "
                     "Install tesseract-ocr or transcribe via the vision bridge (docs/ARCHITECTURE.md).",
                     width=width, height=height)


def scan_inbox(inbox: str | Path, outbox: str | Path) -> list[OcrResult]:
    src = Path(inbox)
    dst = Path(outbox)
    dst.mkdir(parents=True, exist_ok=True)
    results: list[OcrResult] = []
    if not src.is_dir():
        raise NotADirectoryError(f"inbox not found: {src}")
    for item in sorted(src.iterdir()):
        if item.suffix.lower() not in IMAGE_SUFFIXES and item.suffix.lower() not in SIDECAR_SUFFIXES:
            continue
        if item.suffix.lower() in SIDECAR_SUFFIXES:
            result = OcrResult(str(item), "sidecar", item.read_text(encoding="utf-8", errors="ignore").strip(),
                               "plain-text", "text file ingested directly")
        else:
            result = scan_image(item)
        results.append(result)
        payload = result.as_dict()
        payload["scanned_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        out_name = f"{item.stem}{item.suffix}.ocr.json" if item.suffix.lower() in SIDECAR_SUFFIXES else f"{item.stem}.ocr.json"
        (dst / out_name).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return results
