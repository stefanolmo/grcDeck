"""Campi *di modello* di un'entità (colonne tipizzate), dichiarati in ``register_entity(fields=...)``.

Diversi dai custom fields (JSONB, definiti dall'admin): questi sono parte dello schema del modulo,
con tipo, validazione e — se ``editable=False`` — calcolo lato server (solo ``services.set_computed``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime

from django.utils import timezone

from apps.core.exceptions import ApiError

TYPES = (
    "text",
    "long_text",
    "number",
    "date",
    "datetime",  # data e ora (ISO 8601; senza fuso = fuso del server)
    "bool",
    "select",
    "multi_select",  # opzioni statiche (choices)
    "catalog",
    "multi_catalog",  # codici di un catalogo di Amministrazione
    "user",  # utente GRaCe (FK)
    "files",  # allegati: elenco di FileEntry (id)
    "ref",  # riferimento a un'altra entità (FK), vedi ``ref_entity``
    "text_list",  # elenco di testi (JSON), una voce per riga nell'interfaccia
    "json",  # dato strutturato (snapshot): di norma calcolato, sola lettura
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
    ref_entity: str | None = None  # per ``ref``: chiave dell'entità riferita
    min_value: float | None = None  # solo per i numeri
    max_value: float | None = None
    unit: str | None = (
        None  # es. "minutes": la UI mostra e chiede giorni/ore/minuti (valore salvato in minuti)
    )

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
        return [] if f.type in ("multi_select", "multi_catalog", "files", "text_list") else None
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
        if (f.min_value is not None and value < f.min_value) or (
            f.max_value is not None and value > f.max_value
        ):
            _fail(f, "out_of_range")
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
    if t == "datetime":
        return parse_datetime_value(f, value).isoformat()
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
    if t == "files":
        return _clean_files(f, value)
    if t == "json":
        if not isinstance(value, dict | list):
            _fail(f, "invalid_type")
        return value
    if t == "text_list":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            _fail(f, "invalid_type")
        out = [v.strip() for v in value if v.strip()]
        if any(len(v) > 2000 for v in out):
            _fail(f, "too_long")
        return out
    if t == "ref":
        from apps.entities.registry import get_spec

        spec = get_spec(f.ref_entity or "")
        raw = value.get("id") if isinstance(value, dict) else value
        try:
            rid = uuid.UUID(str(raw))
        except ValueError:
            _fail(f, "invalid_type")
        if spec is None or not spec.model.objects.filter(pk=rid).exists():
            _fail(f, "unknown_reference")
        return str(rid)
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


def parse_datetime_value(f: FieldSpec, value) -> datetime:
    """Data e ora con fuso: una stringa senza fuso si legge nel fuso del server (``GRC_TIME_ZONE``)."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            _fail(f, "invalid_date")
    else:
        _fail(f, "invalid_type")
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt.astimezone(UTC)


def _clean_files(f: FieldSpec, value) -> list[str]:
    from apps.entities.models import FileEntry

    if not isinstance(value, list):
        _fail(f, "invalid_type")
    ids = []
    for v in value:
        raw = v.get("id") if isinstance(v, dict) else v
        try:
            ids.append(str(uuid.UUID(str(raw))))
        except ValueError:
            _fail(f, "invalid_file")
    ids = list(dict.fromkeys(ids))
    if FileEntry.objects.filter(pk__in=ids).count() != len(ids):
        _fail(f, "invalid_file")
    return ids


def read(f: FieldSpec, obj):
    """Valore JSON-serializzabile dal modello."""
    if f.type in ("user", "ref"):
        v = getattr(obj, f.name + "_id", None)
        return str(v) if v else None
    v = getattr(obj, f.name)
    if f.type in ("select", "catalog") and v == "":
        return None
    if f.type in ("date", "datetime") and v is not None:
        return v.isoformat() if hasattr(v, "isoformat") else v
    if f.type in ("multi_select", "multi_catalog", "files", "text_list"):
        return list(v or [])
    return v


def write(f: FieldSpec, obj, value):
    if f.type in ("user", "ref"):
        setattr(obj, f.name + "_id", uuid.UUID(value) if value else None)
    elif f.type == "date":
        setattr(obj, f.name, date.fromisoformat(value) if value else None)
    elif f.type == "datetime":
        setattr(obj, f.name, parse_datetime_value(f, value) if value else None)
    elif f.type in ("text", "long_text", "select", "catalog"):
        setattr(obj, f.name, value or "")
    elif f.type == "bool":
        setattr(obj, f.name, bool(value))
    elif f.type in ("multi_select", "multi_catalog", "files", "text_list"):
        setattr(obj, f.name, list(value or []))
    elif (
        f.type == "json" and value is None
    ):  # colonna JSON non nulla: «vuoto» = valore predefinito del modello ([] o {})
        setattr(obj, f.name, obj._meta.get_field(f.name).get_default())
    else:
        setattr(obj, f.name, value)
