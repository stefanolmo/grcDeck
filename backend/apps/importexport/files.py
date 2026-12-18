"""Lettura/scrittura di tabelle in CSV (UTF-8) e Excel (.xlsx)."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime

from apps.core.exceptions import ApiError

MAX_ROWS = 20_000
XLSX_MAGIC = b"PK\x03\x04"


def read_table(data: bytes, filename: str = "") -> tuple[list[str], list[dict]]:
    """Ritorna (intestazioni, righe come dict). Il formato si riconosce dal contenuto."""
    if data[:4] == XLSX_MAGIC:
        return _read_xlsx(data)
    return _read_csv(data)


def _norm_header(h) -> str:
    return str(h).strip() if h is not None else ""


def _read_csv(data: bytes):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ApiError("import_bad_encoding", 400) from exc
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = list(reader)
    if not rows:
        raise ApiError("import_empty", 400)
    headers = [_norm_header(h) for h in rows[0]]
    out = []
    for r in rows[1:]:
        if not any(c.strip() for c in r):
            continue
        out.append({h: (r[i].strip() if i < len(r) else "") for i, h in enumerate(headers) if h})
    return [h for h in headers if h], _limit(out)


def _read_xlsx(data: bytes):
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # file danneggiato
        raise ApiError("import_bad_file", 400) from exc
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    try:
        headers = [_norm_header(h) for h in next(it)]
    except StopIteration as exc:
        raise ApiError("import_empty", 400) from exc
    out = []
    for r in it:
        if r is None or not any(c not in (None, "") for c in r):
            continue
        out.append({h: _cell(r[i]) if i < len(r) else "" for i, h in enumerate(headers) if h})
    return [h for h in headers if h], _limit(out)


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, str):
        return v.strip()
    return v


def _limit(rows):
    if len(rows) > MAX_ROWS:
        raise ApiError("import_too_many_rows", 400, max=MAX_ROWS)
    return rows


def write_table(headers: list[str], rows: list[list], fmt: str) -> tuple[bytes, str, str]:
    """Ritorna (contenuto, content_type, estensione)."""
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(headers)
        w.writerows([["" if c is None else c for c in r] for r in rows])
        return ("\ufeff" + buf.getvalue()).encode("utf-8"), "text/csv; charset=utf-8", "csv"
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(["" if c is None else c for c in r])
    for i, h in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(12, min(40, len(h) + 4))
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return (
        out.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xlsx",
    )
