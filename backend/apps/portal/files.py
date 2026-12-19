"""Controllo dei file caricati dal fornitore: estensione consentita, contenuto coerente, dimensione, nessun file «travestito»."""

from __future__ import annotations

import io
import zipfile

MAX_BYTES = 10 * 1024 * 1024
OOXML = {"docx": "word/", "xlsx": "xl/", "pptx": "ppt/"}
ODF = {
    "odt": b"application/vnd.oasis.opendocument.text",
    "ods": b"application/vnd.oasis.opendocument.spreadsheet",
}
ALLOWED = ("pdf", "docx", "xlsx", "pptx", "odt", "ods", "csv", "txt", "png", "jpg", "jpeg")
MAX_ZIP_ENTRIES = 3000
MAX_ZIP_UNCOMPRESSED = 300 * 1024 * 1024


def extension(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def check(name: str, data: bytes) -> str | None:
    """Codice d'errore (None = file accettato)."""
    ext = extension(name)
    if ext not in ALLOWED:
        return "file_type_not_allowed"
    if not data:
        return "file_empty"
    if len(data) > MAX_BYTES:
        return "file_too_large"
    head = data[:8]
    if ext == "pdf":
        return None if data[:5] == b"%PDF-" else "file_content_mismatch"
    if ext == "png":
        return None if head == b"\x89PNG\r\n\x1a\n" else "file_content_mismatch"
    if ext in ("jpg", "jpeg"):
        return None if data[:3] == b"\xff\xd8\xff" else "file_content_mismatch"
    if ext in ("csv", "txt"):
        return "file_content_mismatch" if b"\x00" in data[:65536] else None
    if data[:4] != b"PK\x03\x04":
        return "file_content_mismatch"
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        infos = z.infolist()
        if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_ZIP_UNCOMPRESSED:
            return "file_content_mismatch"
        names = z.namelist()
        if ext in OOXML:
            return (
                None
                if "[Content_Types].xml" in names and any(n.startswith(OOXML[ext]) for n in names)
                else "file_content_mismatch"
            )
        return (
            None
            if "mimetype" in names and z.read("mimetype").strip() == ODF[ext]
            else "file_content_mismatch"
        )
    except (zipfile.BadZipFile, KeyError, RuntimeError):
        return "file_content_mismatch"
