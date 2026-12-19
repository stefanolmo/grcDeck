"""Servizi dei questionari: struttura delle versioni, esito applicato all'oggetto valutato."""

from __future__ import annotations

import copy
from collections.abc import Callable

from apps.core.exceptions import ApiError
from apps.entities.models import FileEntry

from . import engine

# Scrittura dell'esito sul campo dell'oggetto valutato (mappatura dichiarata nel template: ``outcome.target``).
# Chi possiede l'oggetto registra qui il gestore: ``fn(subject_id, value, user)``. Il blocco 3.7 registra
# ``contract.supply_classification`` e ``contract.supply_risk_level``.
OUTCOME_TARGETS: dict[tuple[str, str], Callable] = {}


def register_outcome_target(entity: str, field: str, fn: Callable) -> None:
    OUTCOME_TARGETS[(entity, field)] = fn


def file_exists(fid: str) -> bool:
    try:
        return FileEntry.objects.filter(pk=fid).exists()
    except Exception:
        return False


def check_structure(struct, *, for_publish=False) -> None:
    errs = engine.validate_structure(struct, for_publish=for_publish)
    if errs:
        raise ApiError("structure_invalid", 400, errors=errs[:50])


def apply_outcome(response, user) -> bool:
    """Scrive l'esito sul campo dichiarato; True se un gestore l'ha applicato."""
    struct = response.template_version.structure or {}
    target = (struct.get("outcome") or {}).get("target")
    code = (response.outcome or {}).get("code")
    if not target or not code or not response.subject_id:
        return False
    fn = OUTCOME_TARGETS.get((target["entity"], target["field"]))
    if fn is None or response.subject_type != target["entity"]:
        return False
    fn(response.subject_id, code, user)
    return True


def clone_structure(struct: dict) -> dict:
    return copy.deepcopy(struct or {"sections": []})
