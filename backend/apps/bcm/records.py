"""Schede BIA (§12.4): pulizia dei dati, ricalcolo di RTO/proposta d'impatto, regole di convalida."""

from __future__ import annotations

from apps.catalogs import queries
from apps.core.exceptions import ApiError

from . import calculations as calc
from . import derived

WINDOW_KEYS = (
    "label",
    "weekdays",
    "time_from",
    "time_to",
    "date_from",
    "date_to",
    "rto",
    "rto_rationale",
)


def clean_windows(raw) -> list[dict]:
    """Normalizza le fasce orarie critiche; rifiuta strutture non valide (la motivazione dell'RTO si pretende alla convalida)."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list) or len(raw) > 20:
        raise ApiError("invalid_field", 400, field="critical_windows", reason="invalid_type")
    out = []
    for i, w in enumerate(raw):
        if not isinstance(w, dict):
            raise ApiError("invalid_field", 400, field="critical_windows", reason="invalid_type")
        c = {k: w.get(k) for k in WINDOW_KEYS}
        c["label"] = str(c["label"] or "").strip()[:100]
        c["rto_rationale"] = str(c["rto_rationale"] or "").strip()[:1000]
        c["date_from"] = c["date_from"] or None
        c["date_to"] = c["date_to"] or None
        if isinstance(c["weekdays"], list):
            c["weekdays"] = sorted(
                {d for d in c["weekdays"] if isinstance(d, int) and not isinstance(d, bool)}
            )
        bad = calc.window_errors(c)
        if bad:
            raise ApiError("bia_window_invalid", 400, index=i, errors=bad)
        out.append(c)
    return out


def clean_macro_areas(raw) -> list[dict]:
    if raw in (None, ""):
        return []
    valid = {i.code for i in queries.items("nis_macro_areas", active_only=False)}
    cats = {i.code for i in queries.items("relevance_categories", active_only=False)}
    if not isinstance(raw, list):
        raise ApiError("invalid_field", 400, field="nis_macro_areas", reason="invalid_type")
    out, seen = [], set()
    for e in raw:
        m = e.get("macro_area") if isinstance(e, dict) else None
        cat = (e.get("category") or None) if isinstance(e, dict) else None
        if m not in valid or (cat and cat not in cats):
            raise ApiError("invalid_field", 400, field="nis_macro_areas", reason="invalid_option")
        if m not in seen:
            seen.add(m)
            out.append({"macro_area": m, "category": cat})
    return out


def recompute(rec, old=None) -> list[str]:
    """Deriva RTO di riferimento, proposta d'impatto e tabella (adattata se l'RTO è cambiato). Ritorna le fasce in avviso."""
    if rec.sl_homogeneous:
        rec.critical_windows, rec.rto_outside = [], None
    else:
        rec.rto_single = None
    rec.rto_reference = calc.reference_rto(rec.sl_homogeneous, rec.rto_single, rec.critical_windows)
    bands, scale = derived.bands(), derived.scale_order()
    rec.impact_table_proposed = calc.impact_proposal(rec.rto_reference, bands, scale) or {}
    warnings: list[str] = []
    table_edited = old is not None and (rec.impact_table or {}) != (old.impact_table or {})
    if rec.rto_reference is None:
        if not table_edited:
            rec.impact_table = {}
    elif not rec.impact_table:
        rec.impact_table = dict(rec.impact_table_proposed)
    elif not table_edited and old is not None and old.rto_reference != rec.rto_reference:
        rec.impact_table, warnings = calc.adapt_impact_table(
            rec.impact_table, old.rto_reference, rec.rto_reference, bands, scale
        )
    return warnings


def record_errors(rec, supporting_systems=None) -> list[dict]:
    """Regole di convalida della scheda (§15): elenco di errori ``{code, ...}``; vuoto = convalidabile."""
    errors: list[dict] = []
    if not rec.owner_unit_id:
        errors.append({"code": "owner_unit_required"})
    if rec.sl_homogeneous:
        if not rec.rto_single:
            errors.append({"code": "rto_required"})
    else:
        if not rec.critical_windows:
            errors.append({"code": "windows_required"})
        for i, w in enumerate(rec.critical_windows or []):
            if not w.get("rto"):
                errors.append({"code": "rto_required", "window": i})
            if not (w.get("rto_rationale") or "").strip():
                errors.append({"code": "rto_rationale_required", "window": i})
        if not rec.rto_outside:
            errors.append({"code": "rto_outside_required"})
    if rec.rpo is None:
        errors.append({"code": "rpo_required"})
    elif rec.rpo < calc.RPO_MIN_MINUTES:
        errors.append({"code": "rpo_too_low", "min": calc.RPO_MIN_MINUTES})
    if rec.rto_reference:
        errors.extend(
            e
            for e in calc.impact_errors(
                rec.impact_table, rec.rto_reference, derived.bands(), derived.scale_order()
            )
        )
    # almeno una macro-area, ma solo se il catalogo ne ha (punto aperto §20.1: finché è vuoto non si può soddisfare)
    if queries.items("nis_macro_areas") and not rec.nis_macro_areas:
        errors.append({"code": "macro_area_required"})
    return errors


def warnings_for(rec) -> list[dict]:
    """Avvisi non bloccanti sulla scheda (§12.7)."""
    out = []
    if not rec.sl_homogeneous and rec.rto_outside:
        for i, w in enumerate(rec.critical_windows or []):
            if isinstance(w.get("rto"), int) and rec.rto_outside < w["rto"]:
                out.append({"code": "rto_outside_below_window", "window": i})
    return out
