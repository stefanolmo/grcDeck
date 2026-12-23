"""Servizi della Continuità operativa: criticità ufficiale e anteprima dei sistemi, report di gerarchia."""

from __future__ import annotations

from apps.catalogs import queries
from apps.entities import services as entity_services
from apps.entities.registry import get_spec
from apps.inventory import activities as hierarchy

from . import calculations as calc
from . import derived


def _activity_rows(system_id) -> list[dict]:
    spec = get_spec("process")
    rows = []
    for a in derived.served_activities([system_id]).get(system_id, []):
        rows.append(
            {
                "id": str(a.pk),
                "code": spec.code(a.incremental_id),
                "name": a.name,
                "rto_reference": a.rto_reference,
                "has_regulations": bool(a.specific_regulations),
            }
        )
    return rows


def system_preview(system) -> dict | None:
    """Criticità «secondo la BIA vigente» con i collegamenti attuali (non salva nulla)."""
    return calc.system_criticality(
        _activity_rows(system.pk), derived.bands(), derived.table1(), derived.scale_order()
    )


def apply_official(system_ids, campaign: dict | None = None) -> int:
    """Calcola e **salva** la criticità ufficiale dei sistemi (da chiamare alla chiusura di una campagna BIA, §12.6).

    Senza attività con RTO il valore resta manuale (con avviso). ``campaign`` = {id, code} da registrare nel dettaglio."""
    spec = get_spec("system")
    order = derived.scale_order()
    changed = 0
    for s in spec.model.objects.filter(pk__in=list(system_ids)):
        detail = system_preview(s)
        if detail is None:
            values = {
                "bia_criticality": s.bia_criticality_manual or None,
                "bia_criticality_source": "manual" if s.bia_criticality_manual else None,
                "bia_detail": {},
            }
        else:
            detail["campaign"] = campaign
            values = {
                "bia_criticality": detail["final"] if detail["final"] in order else None,
                "bia_criticality_source": "bia",
                "bia_detail": detail,
            }
        before = (s.bia_criticality, s.bia_criticality_source, s.bia_detail)
        entity_services.set_computed(spec, s, values, note="bia")
        s.refresh_from_db()
        changed += before != (s.bia_criticality, s.bia_criticality_source, s.bia_detail)
    return changed


def system_bia(system) -> dict:
    """Quanto serve alla scheda «Come è calcolata»: valore ufficiale, anteprima, qualificazioni, rilevanza e mitigazione."""
    order = [i.code for i in queries.items("mitigation_levels", active_only=False)]
    gaps = derived.qualification_gaps(
        system.regulatory_qualifications, system.qualification_details
    )
    undeclared = [
        q
        for q in system.regulatory_qualifications or []
        if derived.criteria_for(q) and q not in (system.qualification_details or {})
    ]
    return {
        "official": {
            "criticality": system.bia_criticality or None,
            "source": system.bia_criticality_source or None,
            "detail": system.bia_detail or None,
        },
        "preview": system_preview(system),
        "served": _activity_rows(system.pk),
        "qualifications": {
            "gaps": gaps,
            "undeclared": undeclared,
        },
        "relevance": {
            "category": system.relevance_category or None,
            "detail": system.relevance_detail or None,
        },
        "mitigation": {
            "min": system.mitigation_level_min or None,
            "applied": system.mitigation_level_applied or None,
            "levels": calc.cumulative_levels(system.mitigation_level_applied or None, order),
        },
        "recovery": {
            "time_guaranteed": system.recovery_time_guaranteed,
            "rpo_guaranteed": system.rpo_guaranteed,
        },
    }


def hierarchy_report() -> list[dict]:
    """Anomalie della gerarchia delle attività (profondità oltre 3, più padri, foglie senza area): non si correggono da sole."""
    spec = get_spec("process")
    parents = hierarchy.parent_map()
    procs = {p.pk: p for p in spec.model.objects.all()}
    order = {pk: p.incremental_id for pk, p in procs.items()}
    dep = hierarchy.depths(parents, order)
    out = []

    def row(p, code, **extra):
        return {
            "id": str(p.pk),
            "code": spec.code(p.incremental_id),
            "name": p.name,
            "issue": code,
            **extra,
        }

    for pk, p in procs.items():
        if len(parents.get(pk, [])) > 1:
            out.append(row(p, "multiple_parents", count=len(parents[pk])))
        if dep.get(pk, 1) > hierarchy.MAX_DEPTH:
            out.append(row(p, "too_deep", level=dep[pk]))
        if p.is_leaf and p.status == "attiva" and not p.owner_unit_id:
            out.append(row(p, "leaf_without_unit"))
    return out
