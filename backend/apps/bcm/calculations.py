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


# --- tabella d'impatto (§12.5) ---------------------------------------------------------------------------------------------
def _ordered(bands: Sequence[dict]) -> list[dict]:
    return sorted(bands, key=lambda b: b["from"])


def impact_proposal(
    rto: int | None, bands: Sequence[dict], scale: Sequence[str]
) -> dict[str, str] | None:
    """Proposta automatica: ``k`` = fascia che contiene l'RTO di riferimento; da ``k`` in poi Alto, poi un livello in meno per
    ogni fascia precedente (mai sotto il più basso)."""
    if rto is None:
        return None
    ordered = _ordered(bands)
    code = band_for(rto, bands)
    if code is None:
        return None
    k = [b["code"] for b in ordered].index(code)
    top = len(scale) - 1
    return {
        b["code"]: scale[top] if i >= k else scale[max(0, top - (k - i))]
        for i, b in enumerate(ordered)
    }


def impact_errors(
    table: dict[str, str] | None,
    rto: int | None,
    bands: Sequence[dict],
    scale: Sequence[str],
) -> list[dict]:
    """Errori di una tabella d'impatto rispetto alle regole della procedura. Lista vuota = valida.

    Fasce da ``k`` in poi: sempre Alto (non modificabili); fasce precedenti: solo aumenti rispetto alla proposta, fino al
    massimo Medio-alto (penultimo livello); la tabella non decresce mai da una fascia alla successiva."""
    proposal = impact_proposal(rto, bands, scale)
    if proposal is None:
        return [{"code": "rto_required"}]
    ordered = _ordered(bands)
    top = len(scale) - 1
    k = [b["code"] for b in ordered].index(band_for(rto, bands))
    errors: list[dict] = []
    table = table or {}
    previous = -1
    for i, b in enumerate(ordered):
        code = b["code"]
        level = table.get(code)
        if level is None:
            errors.append({"code": "missing", "band": code})
            continue
        if level not in scale:
            errors.append({"code": "invalid_level", "band": code})
            continue
        idx = scale.index(level)
        if i >= k:
            if idx != top:
                errors.append({"code": "locked_high", "band": code})
        else:
            if idx < scale.index(proposal[code]):
                errors.append({"code": "below_proposal", "band": code})
            if idx > top - 1:
                errors.append({"code": "above_max", "band": code})
        if idx < previous:
            errors.append({"code": "not_monotonic", "band": code})
        previous = max(previous, idx)
    return errors


def adapt_impact_table(
    current: dict[str, str] | None,
    old_rto: int | None,
    new_rto: int | None,
    bands: Sequence[dict],
    scale: Sequence[str],
) -> tuple[dict[str, str] | None, list[str]]:
    """Ricalcolo al cambio di RTO: tiene gli aumenti manuali ancora validi e avvisa (lista di fasce) per gli altri."""
    new = impact_proposal(new_rto, bands, scale)
    if new is None:
        return None, []
    old = impact_proposal(old_rto, bands, scale) if old_rto is not None else None
    if not current or old is None:
        return new, []
    ordered = _ordered(bands)
    top = len(scale) - 1
    k = [b["code"] for b in ordered].index(band_for(new_rto, bands))
    out: dict[str, str] = {}
    warnings: list[str] = []
    previous = -1
    for i, b in enumerate(ordered):
        code = b["code"]
        value = new[code]
        cur = current.get(code)
        manual = (
            cur in scale
            and old
            and cur != old.get(code)
            and scale.index(cur) > scale.index(old[code])
        )
        if manual and i < k:
            if scale.index(new[code]) <= scale.index(cur) <= top - 1:
                value = cur
            else:
                warnings.append(code)
        elif manual:
            warnings.append(code)  # la fascia ora è in blocco Alto: l'aumento non ha più senso
        if scale.index(value) < previous:  # la tabella non decresce: si alza la fascia successiva
            value = scale[previous]
        previous = scale.index(value)
        out[code] = value
    return out, warnings


# --- fasce orarie critiche (§12.2, §10.5) ------------------------------------------------------------------------------------
def _hhmm(v: str) -> int:
    h, m = v.split(":")
    return int(h) * 60 + int(m)


def window_errors(w: dict) -> list[str]:
    """Errori strutturali di una fascia oraria critica (la motivazione dell'RTO si pretende alla convalida)."""
    from datetime import date as _date

    errors = []
    if not str(w.get("label") or "").strip():
        errors.append("label")
    wd = w.get("weekdays")
    if (
        not isinstance(wd, list)
        or not wd
        or any(isinstance(d, bool) or d not in range(7) for d in wd)
    ):
        errors.append("weekdays")
    try:
        a, b = _hhmm(w["time_from"]), _hhmm(w["time_to"])
        if a == b or not (0 <= a < 1440 and 0 <= b < 1440):
            errors.append("times")
    except (KeyError, ValueError, AttributeError, TypeError):
        errors.append("times")
    try:
        df = _date.fromisoformat(w["date_from"]) if w.get("date_from") else None
        dt = _date.fromisoformat(w["date_to"]) if w.get("date_to") else None
        if (df is None) != (dt is None) or (df and dt and dt < df):
            errors.append("dates")
    except (ValueError, TypeError):
        errors.append("dates")
    rto = w.get("rto")
    if isinstance(rto, bool) or not isinstance(rto, int) or rto < 1:
        errors.append("rto")
    return errors


def window_covers(w: dict, when) -> bool:
    """La fascia copre l'istante ``when`` (datetime nel fuso dell'azienda)? Il giorno della settimana e il periodo dell'anno
    sono quelli di **inizio** della fascia; le fasce possono attraversare la mezzanotte; gli estremi sono inclusi."""
    from datetime import timedelta

    a, b = _hhmm(w["time_from"]), _hhmm(w["time_to"])
    t = when.hour * 60 + when.minute

    def active_on(day) -> bool:
        if day.weekday() not in w["weekdays"]:
            return False
        if w.get("date_from") and w.get("date_to"):
            return w["date_from"] <= day.isoformat() <= w["date_to"]
        return True

    day = when.date()
    if a < b:
        return active_on(day) and a <= t <= b
    return (t >= a and active_on(day)) or (t <= b and active_on(day - timedelta(days=1)))


def reference_rto(
    sl_homogeneous: bool, rto_single: int | None, windows: Sequence[dict]
) -> int | None:
    """RTO di riferimento: con SL omogenei l'RTO unico, altrimenti il minimo tra gli RTO delle fasce critiche."""
    if sl_homogeneous:
        return rto_single
    rtos = [w["rto"] for w in windows if isinstance(w.get("rto"), int)]
    return min(rtos) if rtos else None


# --- RTO applicabile a un'indisponibilità (§10.5) ------------------------------------------------------------------------------
def window_occurrences(w: dict, start, end) -> list[tuple]:
    """Occorrenze (datetime con fuso) della fascia che si sovrappongono all'intervallo chiuso [start, end].

    Il giorno della settimana e il periodo dell'anno sono quelli di inizio della fascia; gli estremi sono inclusi."""
    from datetime import datetime, timedelta

    a, b = _hhmm(w["time_from"]), _hhmm(w["time_to"])
    duration = (b - a) if a < b else (1440 - a + b)
    out = []
    day = start.date() - timedelta(days=1)
    last = end.date()
    while day <= last:
        if day.weekday() in w["weekdays"] and (
            not (w.get("date_from") and w.get("date_to"))
            or w["date_from"] <= day.isoformat() <= w["date_to"]
        ):
            occ_start = datetime.combine(day, datetime.min.time(), tzinfo=start.tzinfo) + timedelta(
                minutes=a
            )
            occ_end = occ_start + timedelta(minutes=duration)
            if occ_start <= end and occ_end >= start:
                out.append((occ_start, occ_end))
        day += timedelta(days=1)
    return out


def applicable_rto(
    sl_homogeneous: bool,
    rto_single: int | None,
    rto_outside: int | None,
    windows: Sequence[dict],
    start,
    end,
) -> tuple[int | None, dict]:
    """RTO applicabile a un'indisponibilità tra ``start`` e ``end`` (regola prudenziale, §10.5 / §20.1quater).

    Con SL omogenei: l'RTO unico. Altrimenti il **minimo** tra gli RTO delle fasce critiche che l'intervallo tocca e,
    se tocca anche orari fuori fascia, l'RTO fuori fascia. Ritorna ``(rto, dettaglio)``."""
    if sl_homogeneous:
        return rto_single, {"basis": "single", "windows": [], "outside": False}
    if end < start:
        end = start
    touched: list[dict] = []
    covered = []
    for w in windows:
        occs = window_occurrences(w, start, end)
        if occs:
            touched.append(w)
            covered += occs
    outside = False
    if end == start:
        outside = not any(oc[0] <= start <= oc[1] for oc in covered)
    else:
        total = (end - start).total_seconds()
        merged: list[list] = []
        for s, e in sorted((max(o[0], start), min(o[1], end)) for o in covered):
            if merged and s <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        outside = sum((e - s).total_seconds() for s, e in merged) < total - 1
    candidates = [w["rto"] for w in touched if isinstance(w.get("rto"), int)]
    if outside and rto_outside:
        candidates.append(rto_outside)
    return (min(candidates) if candidates else None), {
        "basis": "windows",
        "windows": [w.get("label", "") for w in touched],
        "outside": outside,
    }


def format_minutes(m: int | None) -> str:
    if m is None:
        return ""
    d, rest = divmod(int(m), 1440)
    h, mi = divmod(rest, 60)
    parts = [
        f"{d} g" if d else "",
        f"{h} h" if h else "",
        f"{mi} min" if mi or not (d or h) else "",
    ]
    return " ".join(p for p in parts if p)
