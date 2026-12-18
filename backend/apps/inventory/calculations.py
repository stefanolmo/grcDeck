"""Calcoli puri dell'Inventario (nessun accesso al database): testabili in isolamento."""

from __future__ import annotations

from collections.abc import Iterable


def compute_system_criticality(
    process_levels: Iterable[str | None], order: list[str], manual: str | None
) -> tuple[str | None, str | None]:
    """Criticità BIA di un sistema (specifica §4.3).

    ``order`` = codici della scala dal più basso al più alto. Vale il massimo tra le criticità dei processi
    collegati (i livelli vuoti o fuori scala si ignorano); senza nessun processo con criticità vale il valore
    manuale. Ritorna ``(codice, sorgente)`` con sorgente ``computed`` | ``manual`` | ``None``.
    """
    pos = {code: i for i, code in enumerate(order)}
    known = [lv for lv in process_levels if lv in pos]
    if known:
        return max(known, key=pos.__getitem__), "computed"
    if manual:
        return manual, "manual"
    return None, None
