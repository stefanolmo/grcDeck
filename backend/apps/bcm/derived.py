"""Campi derivati della Continuità operativa, ricalcolati con gli hook del motore (§12.2, §12.6, §12.6bis).

- aggregati dei nodi non foglia delle attività (minimo RTO/RPO, massimo per fascia d'impatto, unioni);
- criticità propria dell'attività (Tabella 1 sull'RTO di riferimento);
- categoria di rilevanza e livello di mitigazione dei sistemi (da attività servite e macro-aree);
- controlli sulle qualificazioni regolamentari e sul livello di mitigazione applicato.
"""

from __future__ import annotations

from datetime import date

from django.dispatch import receiver

from apps.catalogs import queries
from apps.catalogs.signals import catalog_changed
from apps.core.exceptions import ApiError
from apps.entities import hooks, services
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec
from apps.inventory import activities

from . import calculations as calc

SYSTEM_LINK = "system-process"


# --- catalogo → strutture per i calcoli -------------------------------------------------------------------------------------
def bands() -> list[dict]:
    return [
        {"code": i.code, "from": i.data.get("from"), "to": i.data.get("to")}
        for i in queries.items("unavailability_bands")
    ]


def table1() -> dict[str, str]:
    return {i.code: i.data.get("criticality") for i in queries.items("rto_criticality")}


def scale_order() -> list[str]:
    return [i.code for i in queries.items("bia_scale", active_only=False)]


def own_criticality(rto) -> str | None:
    return calc.criticality_from_rto(rto, bands(), table1())


# --- aggregati dei nodi non foglia ---------------------------------------------------------------------------------------
def _union_macro(children_values: list[list]) -> list:
    seen: dict = {}
    for lst in children_values:
        for e in lst or []:
            seen.setdefault((e.get("macro_area"), e.get("category")), e)
    return list(seen.values())


def recompute_nodes() -> list:
    """Ricalcola criticità propria (tutte) e aggregati (nodi non foglia). Ritorna gli id delle attività cambiate."""
    spec = get_spec("process")
    if spec is None:
        return []
    procs = {p.pk: p for p in spec.model.objects.all()}
    kids: dict = {}  # un solo padre per figlio: quello della gerarchia calcolata (``parent``)
    for p in procs.values():
        if p.parent_id:
            kids.setdefault(p.parent_id, []).append(p.pk)
    band_codes = [b["code"] for b in bands()]
    values: dict = {}

    def aggregate(pk):
        if pk in values:
            return values[pk]
        p = procs[pk]
        ch = [aggregate(c) for c in kids.get(pk, []) if c in procs]
        if not ch:
            v = {
                "rto_reference": p.rto_reference,
                "rpo": p.rpo,
                "impact_table": p.impact_table or {},
                "nis_macro_areas": p.nis_macro_areas or [],
                "specific_regulations": list(p.specific_regulations or []),
            }
        else:
            rtos = [c["rto_reference"] for c in ch if c["rto_reference"] is not None]
            rpos = [c["rpo"] for c in ch if c["rpo"] is not None]
            rank = queries.rank("bia_scale")
            table = {}
            for b in band_codes:
                lv = [c["impact_table"].get(b) for c in ch if c["impact_table"].get(b) in rank]
                if lv:
                    table[b] = max(lv, key=rank.__getitem__)
            v = {
                "rto_reference": min(rtos) if rtos else None,
                "rpo": min(rpos) if rpos else None,
                "impact_table": table,
                "nis_macro_areas": _union_macro([c["nis_macro_areas"] for c in ch]),
                "specific_regulations": sorted({r for c in ch for r in c["specific_regulations"]}),
            }
        values[pk] = v
        return v

    changed = []
    for pk, p in procs.items():
        v = aggregate(pk)
        want = {"own_criticality": own_criticality(v["rto_reference"]) or ""}
        if not p.is_leaf:  # sui nodi non foglia i valori BIA sono solo aggregati (sola lettura)
            want.update(v)
        cur = {k: getattr(p, k) for k in want}
        if all((cur[k] or None) == (want[k] or None) for k in want):
            continue
        services.set_computed(spec, p, want, note="bia-aggregate")
        changed.append(pk)
    return changed


# --- sistemi: categoria di rilevanza e livello di mitigazione -------------------------------------------------------------
def served_activities(system_ids) -> dict:
    """{sistema: [attività collegate con ``system-process``]}."""
    d = ConnectionDefinition.objects.filter(name=SYSTEM_LINK).first()
    out: dict = {sid: [] for sid in system_ids}
    spec = get_spec("process")
    if d is None or spec is None:
        return out
    links = list(Connection.objects.filter(definition=d, from_id__in=list(system_ids)))
    procs = spec.model.objects.in_bulk({c.to_id for c in links})
    for c in links:
        if c.to_id in procs:
            out[c.from_id].append(procs[c.to_id])
    return out


def relevance_entries(activities_list) -> list[dict]:
    defaults = {
        i.code: i.data.get("relevance_category")
        for i in queries.items("nis_macro_areas", active_only=False)
    }
    out = []
    for a in activities_list:
        for e in a.nis_macro_areas or []:
            out.append(
                {
                    "activity": f"{get_spec('process').code(a.incremental_id)} {a.name}",
                    "macro_area": e.get("macro_area"),
                    "category": e.get("category") or defaults.get(e.get("macro_area")),
                }
            )
    return out


def recompute_relevance(system_ids) -> int:
    sys_spec = get_spec("system")
    ids = list(system_ids)
    if sys_spec is None or not ids:
        return 0
    rank = queries.rank("relevance_categories")
    levels = queries.rank("mitigation_levels")
    level_order = sorted(levels, key=levels.__getitem__)
    mapping = {
        i.code: i.data.get("mitigation_level")
        for i in queries.items("relevance_categories", active_only=False)
    }
    by_system = served_activities(ids)
    changed = 0
    for s in sys_spec.model.objects.filter(pk__in=ids):
        res = calc.max_relevance(relevance_entries(by_system.get(s.pk, [])), rank)
        category = res["category"] if res else ""
        level_min = mapping.get(category) or "" if category else ""
        applied = s.mitigation_level_applied
        if level_min and (
            applied not in level_order or level_order.index(applied) < level_order.index(level_min)
        ):
            applied = level_min
        want = {
            "relevance_category": category,
            "relevance_detail": res or {},
            "mitigation_level_min": level_min,
            "mitigation_level_applied": applied,
        }
        cur = {k: getattr(s, k) for k in want}
        if all((cur[k] or None) == (want[k] or None) for k in want):
            continue
        services.set_computed(sys_spec, s, want, note="relevance")
        changed += 1
    return changed


@hooks.on_connection(SYSTEM_LINK)
def _on_system_link(name, from_ids, to_ids):
    recompute_relevance(from_ids)


@hooks.on_connection(activities.CHILDREN)
def _on_children(name, from_ids, to_ids):
    # dopo l'hook della gerarchia (registrato per primo): aggregati e, per i sistemi serviti, la rilevanza
    changed = recompute_nodes()
    if changed:
        _recompute_relevance_for_activities(changed)


def _recompute_relevance_for_activities(activity_ids) -> None:
    d = ConnectionDefinition.objects.filter(name=SYSTEM_LINK).first()
    if d is None:
        return
    ids = set(
        Connection.objects.filter(definition=d, to_id__in=list(activity_ids)).values_list(
            "from_id", flat=True
        )
    )
    recompute_relevance(ids)


@hooks.on_write("system")
def _on_system_write(spec, obj, user, event):
    if event in ("create", "update"):
        recompute_relevance([obj.pk])


@receiver(catalog_changed)
def _on_catalog_change(sender, catalog, **kwargs):
    if catalog in ("relevance_categories", "nis_macro_areas", "mitigation_levels"):
        sys_spec = get_spec("system")
        if sys_spec is not None:
            recompute_relevance(sys_spec.model.objects.values_list("pk", flat=True))
    elif catalog in ("unavailability_bands", "rto_criticality", "bia_scale"):
        recompute_nodes()


# --- controlli sulle modifiche del sistema ----------------------------------------------------------------------------------
def _bad(code: str, **extra):
    raise ApiError(code, 400, **extra)


def clean_qualification_details(obj) -> dict:
    """Ripulisce ``qualification_details``: solo qualificazioni presenti, criteri e testi validi."""
    raw = obj.qualification_details or {}
    if not isinstance(raw, dict):
        _bad("invalid_field", field="qualification_details")
    out = {}
    for code in obj.regulatory_qualifications or []:
        d = raw.get(code)
        if d is None:
            continue
        if not isinstance(d, dict):
            _bad("invalid_field", field="qualification_details")
        ref_date = (d.get("ict_asset_model_date") or "").strip()
        if ref_date:
            try:
                date.fromisoformat(ref_date)
            except ValueError:
                _bad("invalid_field", field="qualification_details", reason="invalid_date")
        out[code] = {
            "criteria": [str(c) for c in (d.get("criteria") or [])],
            "rationale": str(d.get("rationale") or "").strip()[:2000],
            "ict_asset_model_ref": str(d.get("ict_asset_model_ref") or "").strip()[:200],
            "ict_asset_model_date": ref_date,
        }
    return out


def criteria_for(code: str) -> list[str]:
    return [
        i.code
        for i in queries.items("regulatory_qualification_criteria")
        if i.data.get("qualification") == code
    ]


def qualification_gaps(quals, details) -> dict[str, str]:
    """{qualificazione: motivo} per le qualificazioni i cui criteri non soddisfano la regola (o senza motivazione)."""
    out = {}
    for code in quals or []:
        item = queries.get("regulatory_qualifications", code)
        valid = criteria_for(code)
        d = (details or {}).get(code) or {}
        if not valid:
            continue
        picked = {c for c in d.get("criteria", []) if c in valid}
        rule = (item.data.get("rule") if item else None) or "all"
        met = picked == set(valid) if rule == "all" else bool(picked)
        if not met:
            out[code] = "criteria_unmet"
        elif not (d.get("rationale") or "").strip():
            out[code] = "rationale_required"
    return out


@hooks.before_save("system")
def _before_system_save(obj, user, event):
    spec = get_spec("system")
    old = spec.model.objects.filter(pk=obj.pk).first() if event == "update" else None
    obj.qualification_details = clean_qualification_details(obj)
    # qualificazioni: si controllano solo quelle nuove o con dettagli cambiati (i dati storici non bloccano)
    old_quals = set(old.regulatory_qualifications or []) if old else set()
    old_details = (old.qualification_details or {}) if old else {}
    changed = [
        c
        for c in obj.regulatory_qualifications or []
        if c not in old_quals or obj.qualification_details.get(c) != old_details.get(c)
    ]
    gaps = {} if hooks.is_importing() else qualification_gaps(changed, obj.qualification_details)
    if gaps:
        code, reason = next(iter(gaps.items()))
        _bad(f"qualification_{reason}", qualification=code)
    # livello di mitigazione applicato: solo in aumento, con motivazione
    applied, minimum = obj.mitigation_level_applied, obj.mitigation_level_min
    order = sorted(queries.rank("mitigation_levels"), key=queries.rank("mitigation_levels").get)
    if applied and applied not in order:
        _bad("invalid_field", field="mitigation_level_applied")
    if applied and minimum and order.index(applied) < order.index(minimum):
        _bad("mitigation_level_below_minimum", minimum=minimum)
    if applied and (not minimum or order.index(applied) > order.index(minimum)):
        if not obj.mitigation_rationale.strip():
            _bad("mitigation_rationale_required")
