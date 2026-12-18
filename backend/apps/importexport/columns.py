"""Conversione cella ⇄ valore, per tipo di colonna. Liste separate da `;` o a capo."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime

from django.contrib.auth import get_user_model

TRUE = {"1", "true", "yes", "y", "si", "sì", "x", "vero"}
FALSE = {"0", "false", "no", "n", "falso"}


class CellError(Exception):
    def __init__(self, code: str, **extra):
        self.code, self.extra = code, extra
        super().__init__(code)


def split_list(raw) -> list[str]:
    if raw is None or raw == "":
        return []
    return [p.strip() for p in re.split(r"[;\n]", str(raw)) if p.strip()]


def parse(kind: str, raw):
    """Valore normalizzato; ``None``/``[]`` = cella vuota."""
    empty = raw is None or raw == ""
    if kind == "lines":
        return (
            [p.strip() for p in str(raw).replace("\r", "").split("\n") if p.strip()]
            if raw not in (None, "")
            else []
        )
    if kind in ("list", "user_list", "code_list"):
        return split_list(raw)
    if empty:
        return None
    if kind == "text":
        return str(raw).strip()
    if kind == "number":
        if isinstance(raw, bool):
            raise CellError("invalid_number")
        if isinstance(raw, int | float):
            return raw
        try:
            f = float(str(raw).replace(",", "."))
        except ValueError as exc:
            raise CellError("invalid_number") from exc
        return int(f) if f.is_integer() else f
    if kind == "bool":
        s = str(raw).strip().lower()
        if s in TRUE:
            return True
        if s in FALSE:
            return False
        raise CellError("invalid_bool")
    if kind == "date":
        s = str(raw).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(s[:10], fmt).date().isoformat()
            except ValueError:
                continue
        raise CellError("invalid_date")
    if kind in ("user", "ref"):
        return _user_id(str(raw).strip()) if kind == "user" else str(raw).strip()
    raise CellError("invalid_kind")


def _user_id(email: str) -> str:
    u = get_user_model().objects.filter(email__iexact=email).first()
    if u is None:
        raise CellError("unknown_user", value=email)
    return str(u.pk)


def user_ids(emails: list[str]) -> list[str]:
    return [_user_id(e) for e in emails]


def fmt(kind: str, value):
    """Valore → cella (inverso di ``parse``)."""
    if value is None or value == "":
        return ""
    if kind == "lines":
        return "\n".join(str(v) for v in value)
    if kind in ("list", "user_list", "code_list"):
        return ";".join(str(v) for v in value)
    if kind == "bool":
        return "sì" if value else "no"
    if kind == "user":
        u = get_user_model().objects.filter(pk=uuid.UUID(str(value))).first()
        return u.email if u else ""
    if kind == "date" and isinstance(value, date):
        return value.isoformat()
    return value
