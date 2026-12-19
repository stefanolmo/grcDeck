"""Calcoli puri del modulo Rischi (specifica §5): nessun accesso al database, tutti sui dati dello snapshot di campagna."""

from __future__ import annotations

from collections.abc import Iterable


# --- scale, punteggio, fasce ------------------------------------------------------------------------------
def values(snap: dict, key: str) -> dict[str, float]:
    return {i["code"]: i["value"] for i in snap.get(key, [])}


def risk_score(prob_code: str | None, impact_code: str | None, snap: dict) -> int | None:
    """Punteggio = probabilità × impatto (valori dalle scale dello snapshot); ``None`` se manca uno dei due."""
    p, i = (
        values(snap, "probability_scale").get(prob_code or ""),
        values(snap, "impact_scale").get(impact_code or ""),
    )
    return None if p is None or i is None else int(p * i)


def max_impact_code(codes: Iterable[str | None], snap: dict) -> str | None:
    """L'impatto del rischio è il massimo tra le dimensioni R/I/D valutate."""
    vals = values(snap, "impact_scale")
    known = [c for c in codes if c in vals]
    return max(known, key=vals.__getitem__) if known else None


def band_for(score: int | None, snap: dict) -> str | None:
    if score is None:
        return None
    for b in snap.get("risk_bands", []):
        if b["min"] <= score <= b["max"]:
            return b["code"]
    return None


def band_priority(band_code: str | None, snap: dict) -> str | None:
    """Priorità (alta/media/bassa) che le azioni ereditano da una fascia di rischio."""
    for b in snap.get("risk_bands", []):
        if b["code"] == band_code:
            return b.get("action_priority")
    return None


def above_threshold(score: int | None, snap: dict) -> bool:
    return score is not None and score > snap.get("threshold", 0)


# --- gruppi omogenei, criticità, applicabilità ---------------------------------------------------------------------
def propose_group(factors: Iterable[str], groups: list[dict]) -> str | None:
    """Primo gruppo (per priorità) il cui fattore determinante è presente; altrimenti il gruppo residuale (senza fattore)."""
    present = set(factors)
    ordered = sorted(groups, key=lambda g: g["rule_priority"])
    for g in ordered:
        if g.get("rule_factor") and g["rule_factor"] in present:
            return g["code"]
    return next((g["code"] for g in ordered if not g.get("rule_factor")), None)


def reference_criticality(levels: Iterable[str | None], bia_order: list[str]) -> str | None:
    """Criterio prudenziale: criticità BIA più alta tra i sistemi del gruppo."""
    pos = {c: i for i, c in enumerate(bia_order)}
    known = [lv for lv in levels if lv in pos]
    return max(known, key=pos.__getitem__) if known else None


def proposed_impact(bia_code: str | None, snap: dict) -> str | None:
    """Livello di impatto proposto per una criticità BIA (catalogo di mappatura nello snapshot)."""
    return snap.get("bia_impact_map", {}).get(bia_code or "")


def propose_applicability(
    scenario_factors: Iterable[str], systems_factors: list[Iterable[str]]
) -> str:
    """Senza fattori: sempre applicabile; altrimenti applicabile se almeno un sistema del gruppo ha almeno un fattore."""
    wanted = set(scenario_factors)
    if not wanted:
        return "applicable"
    return "applicable" if any(wanted & set(f) for f in systems_factors) else "not_applicable"


def default_applicability(proposed: str) -> str:
    return "applicable" if proposed == "applicable" else "excluded"


# --- piano di trattamento ----------------------------------------------------------------------------------------------
def rank_items(items: list[dict]) -> dict:
    """Posizione (1 = massima priorità): residuo attuale decrescente, poi inerente decrescente, poi codice scenario."""
    ordered = sorted(
        items,
        key=lambda i: (
            -(i["current_score"] or 0),
            -(i["inherent_score"] or 0),
            i["scenario_code"] or "",
        ),
    )
    return {i["id"]: n for n, i in enumerate(ordered, start=1)}


def default_implementation_date(dates: Iterable) -> object | None:
    """Data di implementazione proposta: la scadenza più lontana tra le azioni collegate."""
    known = [d for d in dates if d]
    return max(known) if known else None


def validate_item(rules: dict | None, item: dict) -> list[str]:
    """Errori (codici) di una riga di piano secondo le regole dell'opzione scelta. Gli avvisi non sono errori."""
    if not item.get("option"):
        return ["option_required"]
    rules = rules or {}
    errors = []
    measures = rules.get("measures", "optional")
    if measures == "required" and item["measures"] < 1:
        errors.append("measures_required")
    if measures == "none" and item["measures"] > 0:
        errors.append("measures_not_allowed")
    if rules.get("rationale_required") and not (item.get("rationale") or "").strip():
        errors.append("rationale_required")
    if measures != "none" and item["owners"] < 1:
        errors.append("owner_required")
    return errors


def item_warnings(rules: dict | None, item: dict) -> list[str]:
    warns = []
    if (
        (rules or {}).get("measures") == "required"
        and item.get("expected_score") is not None
        and item.get("current_score") is not None
    ):
        if item["expected_score"] >= item["current_score"]:
            warns.append("expected_not_lower")
    d, due = item.get("implementation_date"), item.get("latest_action_due")
    if d and due and d < due:
        warns.append("date_before_actions")
    return warns
