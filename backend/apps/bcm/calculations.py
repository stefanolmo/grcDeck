"""Calcoli puri della Continuità operativa (specifica §12): nessun accesso al database, testati in isolamento.

Le durate sono in **minuti**. I codici di scala e di fascia arrivano dai cataloghi (mai cablati qui).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

# Durata minima dell'RPO (§12.2): 5 minuti.
RPO_MIN_MINUTES = 5


# --- fasce di indisponibilità e Tabella 1 -----------------------------------------------------------------------------
def band_for(minutes: int, bands: Sequence[dict]) -> str | None:
    """Codice della fascia che contiene ``minutes`` (limiti inclusi; ``to`` vuoto = nessun limite superiore).

    ``bands`` = [{"code", "from", "to"}] in qualunque ordine."""
    for b in sorted(bands, key=lambda x: x["from"]):
        if minutes >= b["from"] and (b["to"] is None or minutes <= b["to"]):
            return b["code"]
    return None


def criticality_from_rto(
    rto: int | None, bands: Sequence[dict], table1: dict[str, str]
) -> str | None:
    """Tabella 1 (§12.6): RTO → criticità."""
    if rto is None:
        return None
    code = band_for(rto, bands)
    return table1.get(code) if code else None


def raise_level(level: str, steps: int, order: Sequence[str]) -> str:
    """Sale di ``steps`` livelli sulla scala (dal più basso al più alto), senza superare l'ultimo."""
    return order[min(order.index(level) + steps, len(order) - 1)]


# --- criticità del sistema (§12.6) --------------------------------------------------------------------------------------
def system_criticality(
    activities: Sequence[dict],
    bands: Sequence[dict],
    table1: dict[str, str],
    order: Sequence[str],
) -> dict | None:
    """Criticità del sistema dalle attività/servizi che serve.

    ``activities`` = [{"id", "code", "name", "rto_reference" (minuti o None), "has_regulations" (bool)}].
    Ritorna il dettaglio del calcolo ``{rto_min, determined_by, base, plus_activities, plus_regulations, final, served}``
    oppure ``None`` se nessuna attività ha un RTO (il valore resta manuale, con avviso).
    """
    with_rto = [a for a in activities if a.get("rto_reference") is not None]
    if not with_rto:
        return None
    determining = min(with_rto, key=lambda a: a["rto_reference"])
    rto_min = determining["rto_reference"]
    base = criticality_from_rto(rto_min, bands, table1)
    if base is None or base not in order:
        return None
    plus_activities = len(activities) > 1
    plus_regulations = any(a.get("has_regulations") for a in activities)
    final = raise_level(base, int(plus_activities) + int(plus_regulations), order)
    return {
        "rto_min": rto_min,
        "determined_by": {k: determining.get(k) for k in ("id", "code", "name")},
        "base": base,
        "plus_activities": plus_activities,
        "plus_regulations": plus_regulations,
        "final": final,
        "served": len(activities),
    }


# --- categoria di rilevanza, livello di mitigazione, requisiti applicabili (§12.6bis) ---------------------------------
def max_relevance(entries: Iterable[dict], rank: dict[str, int]) -> dict | None:
    """Categoria di rilevanza più elevata tra le associazioni attività ↔ macro-area.

    ``entries`` = [{"activity": "<codice o nome>", "macro_area": codice, "category": codice o None}]; le categorie vuote
    o fuori catalogo si ignorano. Ritorna ``{category, determined_by: [le associazioni che la determinano]}`` o ``None``."""
    known = [e for e in entries if e.get("category") in rank]
    if not known:
        return None
    top = max(rank[e["category"]] for e in known)
    return {
        "category": next(e["category"] for e in known if rank[e["category"]] == top),
        "determined_by": [e for e in known if rank[e["category"]] == top],
    }


def cumulative_levels(level: str | None, order: Sequence[str]) -> list[str]:
    """I livelli di mitigazione sono cumulativi: L3 = L1 + L2 + L3."""
    if level is None or level not in order:
        return []
    return list(order[: order.index(level) + 1])


def max_level(a: str | None, b: str | None, order: Sequence[str]) -> str | None:
    known = [x for x in (a, b) if x in order]
    return max(known, key=order.index) if known else None


def requirement_applies(
    req_level: str | None, system_level: str | None, order: Sequence[str]
) -> bool:
    """Un requisito con livello si applica a un sistema se ``livello requisito ≤ livello applicato del sistema``.

    Senza livello sul requisito non è legato ai livelli (ritorna ``True``); senza livello sul sistema solo quelli senza livello."""
    if req_level is None or req_level == "":
        return True
    if system_level not in order or req_level not in order:
        return False
    return order.index(req_level) <= order.index(system_level)
