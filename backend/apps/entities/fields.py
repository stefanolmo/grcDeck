"""Validazione e normalizzazione dei valori dei custom fields, per tipo."""

from __future__ import annotations

import re
import uuid
from datetime import date
from urllib.parse import urlparse

from .models import CustomFieldDefinition, FieldType

MAX_TEXT = 500
MAX_LONG_TEXT = 20_000
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,59}$")
# Tono (colore semantico) opzionale di un'opzione: vedi frontend/src/brand.ts e global.css
TONES = ("neutral", "info", "ok", "warn", "high", "critical")


class FieldError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def option_values(defn: CustomFieldDefinition) -> list[str]:
    return [o["value"] for o in defn.options]


def _is_empty(value) -> bool:
    return value is None or value == "" or value == []


def clean_value(defn: CustomFieldDefinition, value):
    """Ritorna il valore normalizzato (None = vuoto) o solleva FieldError(code)."""
    if _is_empty(value):
        if defn.required:
            raise FieldError("required")
        return None
    t = defn.type
    if t == FieldType.TEXT or t == FieldType.LONG_TEXT:
        if not isinstance(value, str):
            raise FieldError("invalid_type")
        limit = MAX_TEXT if t == FieldType.TEXT else MAX_LONG_TEXT
        if len(value) > limit:
            raise FieldError("too_long")
        return value.strip() if t == FieldType.TEXT else value
    if t == FieldType.NUMBER:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise FieldError("invalid_type")
        return value
    if t == FieldType.DATE:
        if not isinstance(value, str):
            raise FieldError("invalid_type")
        try:
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError as exc:
            raise FieldError("invalid_date") from exc
    if t == FieldType.CHECKBOX:
        if not isinstance(value, bool):
            raise FieldError("invalid_type")
        return value
    if t == FieldType.LINK:
        if not isinstance(value, str) or len(value) > 2000:
            raise FieldError("invalid_type")
        parsed = urlparse(value.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise FieldError("invalid_link")
        return value.strip()
    if t == FieldType.SELECT:
        if not isinstance(value, str) or value not in option_values(defn):
            raise FieldError("invalid_option")
        return value
    if t == FieldType.MULTI_SELECT:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise FieldError("invalid_type")
        valid = set(option_values(defn))
        if any(v not in valid for v in value):
            raise FieldError("invalid_option")
        return list(dict.fromkeys(value))
    if t == FieldType.FILE:
        return _clean_files(value)
    raise FieldError("invalid_type")


def _clean_files(value) -> list[str]:
    from .models import FileEntry

    if not isinstance(value, list):
        raise FieldError("invalid_type")
    ids = []
    for v in value:
        raw = v.get("id") if isinstance(v, dict) else v
        try:
            ids.append(str(uuid.UUID(str(raw))))
        except ValueError as exc:
            raise FieldError("invalid_file") from exc
    ids = list(dict.fromkeys(ids))
    if FileEntry.objects.filter(pk__in=ids).count() != len(ids):
        raise FieldError("invalid_file")
    return ids


def validate_definition(*, type_, options, default, required) -> list:
    """Controlli di coerenza sulla definizione stessa. Ritorna le opzioni normalizzate."""
    clean_opts = []
    if type_ in (FieldType.SELECT, FieldType.MULTI_SELECT):
        if not isinstance(options, list) or not options:
            raise FieldError("options_required")
        seen = set()
        for o in options:
            val = o.get("value") if isinstance(o, dict) else None
            if not isinstance(val, str) or not SLUG_RE.match(val) or val in seen:
                raise FieldError("invalid_options")
            seen.add(val)
            labels = o.get("labels") or {}
            if not isinstance(labels, dict):
                raise FieldError("invalid_options")
            opt = {"value": val, "labels": {k: str(v) for k, v in labels.items()}}
            tone = o.get("tone")
            if tone:
                if tone not in TONES:
                    raise FieldError("invalid_options")
                opt["tone"] = tone
            clean_opts.append(opt)
    elif options:
        raise FieldError("options_not_allowed")
    return clean_opts
