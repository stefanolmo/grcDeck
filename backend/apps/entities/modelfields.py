"""Campi *di modello* di un'entità (colonne tipizzate), dichiarati in ``register_entity(fields=...)``.

Diversi dai custom fields (JSONB, definiti dall'admin): questi sono parte dello schema del modulo,
con tipo, validazione e — se ``editable=False`` — calcolo lato server (solo ``services.set_computed``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from apps.core.exceptions import ApiError

TYPES = (
    "text",
    "long_text",
    "number",
    "date",
    "bool",
    "select",
    "multi_select",  # opzioni statiche (choices)
    "catalog",
    "multi_catalog",  # codici di un catalogo di Amministrazione
    "user",  # utente GRaCe (FK)
)


@dataclass(frozen=True)
class FieldSpec:
    name: str
    type: str
    required: bool = False
    editable: bool = True  # False = calcolato: non scrivibile da API
    catalog: str | None = None
    choices: tuple[str, ...] = ()
    computed_by: str | None = None  # chi lo calcola (informativo per la UI)
    max_length: int = 500
    default: object = None  # valore iniziale in creazione se il campo non è indicato

    def __post_init__(self):
        if self.type not in TYPES:
            raise ValueError(f"tipo di campo sconosciuto: {self.type}")


def _fail(f: FieldSpec, reason: str):
    raise ApiError("invalid_field", 400, field=f.name, reason=reason)


def _valid_codes(f: FieldSpec) -> set[str]:
    from apps.catalogs import queries

    return set(queries.codes(f.catalog))


def clean(f: FieldSpec, value, *, strict: bool = True):
    """Valore normalizzato (None = vuoto) o ApiError(invalid_field).

    ``strict=False`` (scritture interne di campi calcolati) non richiede che il codice di catalogo sia ancora attivo."""
    if value is None or value == "" or value == []:
        if f.required:
            _fail(f, "required")
        return [] if f.type in ("multi_select", "multi_catalog") else None
    t = f.type
    if t in ("text", "long_text"):
        if not isinstance(value, str):
            _fail(f, "invalid_type")
        if len(value) > (20_000 if t == "long_text" else f.max_length):
            _fail(f, "too_long")
        return value.strip() if t == "text" else value
    if t == "number":
        if isinstance(value, bool) or not isinstance(value, int | float):
            _fail(f, "invalid_type")
        return value
    if t == "bool":
        if not isinstance(value, bool):
            _fail(f, "invalid_type")
        return value
    if t == "date":
        if not isinstance(value, str):
            _fail(f, "invalid_type")
        try:
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError:
            _fail(f, "invalid_date")
    if t == "select":
        if value not in f.choices:
            _fail(f, "invalid_option")
        return value
    if t == "catalog":
        if not isinstance(value, str) or (strict and value not in _valid_codes(f)):
            _fail(f, "invalid_option")
        return value
    if t in ("multi_select", "multi_catalog"):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            _fail(f, "invalid_type")
        valid = set(f.choices) if t == "multi_select" else _valid_codes(f)
        if any(v not in valid for v in value):
            _fail(f, "invalid_option")
        return list(dict.fromkeys(value))
    if t == "user":
        from django.contrib.auth import get_user_model

        try:
            uid = uuid.UUID(str(value))
        except ValueError:
            _fail(f, "invalid_type")
        if not get_user_model().objects.filter(pk=uid, is_active=True).exists():
            _fail(f, "unknown_user")
        return str(uid)
    _fail(f, "invalid_type")


def read(f: FieldSpec, obj):
    """Valore JSON-serializzabile dal modello."""
    if f.type == "user":
        v = getattr(obj, f.name + "_id", None)
        return str(v) if v else None
    v = getattr(obj, f.name)
    if f.type in ("select", "catalog") and v == "":
        return None
    if f.type == "date" and v is not None:
        return v.isoformat() if hasattr(v, "isoformat") else v
    if f.type in ("multi_select", "multi_catalog"):
        return list(v or [])
    return v


def write(f: FieldSpec, obj, value):
    if f.type == "user":
        setattr(obj, f.name + "_id", uuid.UUID(value) if value else None)
    elif f.type == "date":
        setattr(obj, f.name, date.fromisoformat(value) if value else None)
    elif f.type in ("text", "long_text", "select", "catalog"):
        setattr(obj, f.name, value or "")
    elif f.type == "bool":
        setattr(obj, f.name, bool(value))
    elif f.type in ("multi_select", "multi_catalog"):
        setattr(obj, f.name, list(value or []))
    else:
        setattr(obj, f.name, value)
