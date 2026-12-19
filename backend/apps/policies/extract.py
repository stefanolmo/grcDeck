"""Estrazione del testo da docx e pdf, con limiti: sono file non attendibili (archivi compressi, PDF malformati)."""

from __future__ import annotations

import io
import zipfile

MAX_TEXT = 2_000_000  # caratteri
MAX_UNCOMPRESSED = 60 * 1024 * 1024  # byte, per i docx (zip)
MAX_PDF_PAGES = 600
DOCX_MAGIC, PDF_MAGIC = b"PK\x03\x04", b"%PDF"


class Unsupported(Exception):
    pass


def kind_of(data: bytes, name: str = "") -> str | None:
    if data[:4] == PDF_MAGIC:
        return "pdf"
    if data[:4] == DOCX_MAGIC and (
        name.lower().endswith(".docx") or b"word/" in data[:4096] or name == ""
    ):
        return "docx"
    return None


def extract_docx(data: bytes) -> str:
    from docx import Document

    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNCOMPRESSED:
            raise ValueError("docx_too_large")
    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(p for p in parts if p.strip())[:MAX_TEXT]


def extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if len(reader.pages) > MAX_PDF_PAGES:
        raise ValueError("pdf_too_many_pages")
    out, size = [], 0
    for page in reader.pages:
        text = (page.extract_text() or "").strip()
        out.append(text)
        size += len(text)
        if size > MAX_TEXT:
            break
    return "\n".join(p for p in out if p)[:MAX_TEXT]


def extract(data: bytes, name: str = "") -> str:
    kind = kind_of(data, name)
    if kind == "docx":
        return extract_docx(data)
    if kind == "pdf":
        return extract_pdf(data)
    raise Unsupported(name)
