"""Viste di analisi della BIA: sistemi della campagna, controlli di coerenza (§12.7), dipendenze a cascata (§12.8)."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from django.utils import timezone

from apps.catalogs import queries
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec

from . import calculations as calc
from . import derived
from .models import BiaCampaign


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


def _linked(def_name: str, **kw) -> list:
    d = ConnectionDefinition.objects.filter(name=def_name).first()
    if d is None:
        return []
    field = "from_id" if "from_id" in kw else "to_id"
    other = "to_id" if field == "from_id" else "from_id"
    return list(Connection.objects.filter(definition=d, **kw).values_list(other, flat=True))


# --- sistemi della campagna -------------------------------------------------------------------------------------------------
def campaign_systems(campaign: BiaCampaign) -> dict:
    """Righe per sistema (§12.6ter). Chiusa: l'esito congelato. In corso: anteprima calcolata dalle schede."""
    if campaign.status == "closed":
        return {
            "final": True,
            "results": [
                {
                    "system_id": str(r.system_id),
                    "code": r.system_code,
                    "name": r.system_name,
                    "criticality": r.criticality or None,
                    "source": r.criticality_source or None,
                    "detail": r.detail or None,
                    "served": r.served,
                    "rto_min": r.rto_min,
                    "rpo_min": r.rpo_min,
                    "psnc": r.psnc,
                    "nis2": r.nis2,
                    "relevance_category": r.relevance_category or None,
                    "mitigation_level": r.mitigation_level or None,
                }
                for r in campaign.system_results.all()
            ],
        }
    sspec, pspec = get_spec("system"), get_spec("process")
    bands, table1, order = derived.bands(), derived.table1(), derived.scale_order()
    rank = queries.rank("relevance_categories")
    levels = {
        i.code: i.data.get("mitigation_level")
        for i in queries.items("relevance_categories", active_only=False)
    }
    recs = {
        r.activity_id: r
        for r in campaign.records.filter(superseded=False).select_related("activity")
    }
    by_system: dict = {}
    for r in recs.values():
        for sid in _linked("bia-record-system", from_id=r.pk):
            by_system.setdefault(sid, []).append(r)
    node_links = derived.served_activities([s.pk for s in sspec.model.objects.all()])
    out = []
    for s in sspec.model.objects.exclude(status="dismesso").order_by("incremental_id"):
        rows, rpos, entries = [], [], []
        for r in by_system.get(s.pk, []):
            a = r.activity
            rows.append(
                {
                    "id": str(a.pk),
                    "code": pspec.code(a.incremental_id),
                    "name": a.name,
                    "rto_reference": r.rto_reference,
                    "has_regulations": bool(r.specific_regulations),
                }
            )
            if r.rpo is not None:
                rpos.append(r.rpo)
            entries += derived.relevance_entries(
                [
                    SimpleNamespace(
                        nis_macro_areas=r.nis_macro_areas,
                        incremental_id=a.incremental_id,
                        name=a.name,
                    )
                ]
            )
        for a in node_links.get(
            s.pk, []
        ):  # collegamenti a nodi non foglia (o attività senza scheda): valori attuali
            if str(a.pk) not in {x["id"] for x in rows} and a.pk not in recs:
                rows.append(
                    {
                        "id": str(a.pk),
                        "code": pspec.code(a.incremental_id),
                        "name": a.name,
                        "rto_reference": a.rto_reference,
                        "has_regulations": bool(a.specific_regulations),
                    }
                )
                if a.rpo is not None:
                    rpos.append(a.rpo)
                entries += derived.relevance_entries([a])
        detail = calc.system_criticality(rows, bands, table1, order)
        rel = calc.max_relevance(entries, rank)
        quals = set(s.regulatory_qualifications or [])
        crit = detail["final"] if detail else (s.bia_criticality_manual or None)
        out.append(
            {
                "system_id": str(s.pk),
                "code": sspec.code(s.incremental_id),
                "name": s.name,
                "criticality": crit,
                "source": "bia" if detail else ("manual" if crit else None),
                "detail": detail,
                "served": rows,
                "rto_min": detail["rto_min"] if detail else None,
                "rpo_min": min(rpos) if rpos else None,
                "psnc": "BENE_ICT" in quals,
                "nis2": "SIGNIFICATIVO" in quals,
                "relevance_category": rel["category"] if rel else None,
                "mitigation_level": (levels.get(rel["category"]) if rel else None)
                or s.mitigation_level_applied
                or None,
            }
        )
    return {"final": False, "results": out}


# --- coerenza (§12.7) -----------------------------------------------------------------------------------------------------------
def coherence(campaign: BiaCampaign | None = None) -> list[dict]:
    """Avvisi (mai blocchi). Con ``campaign``: schede e sistemi di quella campagna; senza: lo stato attuale."""
    pspec, sspec = get_spec("process"), get_spec("system")
    out: list[dict] = []

    def add(code, **extra):
        out.append({"code": code, **extra})

    def act_ref(a):
        return {
            "entity": "process",
            "id": str(a.pk),
            "label": f"{pspec.code(a.incremental_id)} {a.name}",
        }

    # attività foglia con RTO ma senza sistemi collegati
    leaves = list(pspec.model.objects.filter(is_leaf=True, status="attiva").exclude(bia_source={}))
    linked = {a.pk: bool(_linked("system-process", to_id=a.pk)) for a in leaves}
    for a in leaves:
        if not linked[a.pk]:
            add("leaf_without_systems", **act_ref(a))
        if not a.sl_homogeneous and a.rto_outside:
            for w in a.critical_windows or []:
                if isinstance(w.get("rto"), int) and a.rto_outside < w["rto"]:
                    add("rto_outside_below_window", **act_ref(a))
                    break
    if campaign is not None:
        for r in campaign.records.filter(superseded=False).select_related("activity"):
            if r.status == "validated" and not _linked("bia-record-system", from_id=r.pk):
                add("record_without_systems", entity="process", id=str(r.activity_id), label=r.name)
            for w in records_warnings(r):
                add(w["code"], entity="process", id=str(r.activity_id), label=r.name)
    # capacità di ripristino garantite vs RTO/RPO delle attività servite
    served = derived.served_activities([s.pk for s in sspec.model.objects.all()])
    for s in sspec.model.objects.exclude(status="dismesso"):
        acts = served.get(s.pk, [])
        rtos = [a.rto_reference for a in acts if a.rto_reference is not None]
        rpos = [a.rpo for a in acts if a.rpo is not None]
        ref = {
            "entity": "system",
            "id": str(s.pk),
            "label": f"{sspec.code(s.incremental_id)} {s.name}",
        }
        if (
            s.recovery_time_guaranteed is not None
            and rtos
            and s.recovery_time_guaranteed > min(rtos)
        ):
            add("recovery_exceeds_rto", **ref, guaranteed=s.recovery_time_guaranteed, rto=min(rtos))
        if s.rpo_guaranteed is not None and rpos and s.rpo_guaranteed > min(rpos):
            add("rpo_exceeds", **ref, guaranteed=s.rpo_guaranteed, rpo=min(rpos))
        gaps = derived.qualification_gaps(s.regulatory_qualifications, s.qualification_details)
        undeclared = [
            q
            for q in s.regulatory_qualifications or []
            if derived.criteria_for(q) and q not in (s.qualification_details or {})
        ]
        if gaps or undeclared:
            add("qualification_not_declared", **ref)
    out.extend(_extra_checks(campaign))
    return out


def records_warnings(r) -> list[dict]:
    from . import records

    return records.warnings_for(r)


_EXTRA: list = []


def register_check(fn):
    """I moduli successivi (piani, test) aggiungono i loro controlli di coerenza: ``fn(campaign) -> [avviso]``."""
    _EXTRA.append(fn)
    return fn


def _extra_checks(campaign) -> list[dict]:
    out: list[dict] = []
    for fn in _EXTRA:
        out.extend(fn(campaign))
    return out


# --- dipendenze a cascata (§12.8) ---------------------------------------------------------------------------------------------
def systems_of(kind: str, obj_id) -> list:
    """Sistemi toccati da un sistema, un fornitore (→ contratti → sistemi) o una sede (→ hardware e sottocomponenti → sistemi)."""
    if kind == "system":
        return [obj_id]
    if kind == "supplier":
        contracts = _linked("contract-organization", to_id=obj_id)
        return list({s for c in contracts for s in _linked("contract-system", from_id=c)})
    if kind == "site":
        hw = set(_linked("hardware-site", to_id=obj_id))
        frontier = set(hw)
        while frontier:  # componenti dell'hardware (un rack contiene server)
            nxt = {c for h in frontier for c in _linked("hardware-children", from_id=h)} - hw
            hw |= nxt
            frontier = nxt
        return list({s for h in hw for s in _linked("system-hardware", to_id=h)})
    return []


def in_critical_window(windows: list, when: datetime) -> bool:
    return any(calc.window_covers(w, when) for w in windows or [])


def dependencies(kind: str, obj_id) -> dict:
    """Attività e servizi impattati, con RTO, fasce critiche e indicatore «ora siamo in fascia critica»."""
    pspec, sspec = get_spec("process"), get_spec("system")
    now = timezone.localtime()
    sys_ids = systems_of(kind, obj_id)
    systems = {s.pk: s for s in sspec.model.objects.filter(pk__in=sys_ids)}
    served = derived.served_activities(list(systems))
    acts: dict = {}
    for sid, lst in served.items():
        for a in lst:
            e = acts.setdefault(
                a.pk,
                {
                    "id": str(a.pk),
                    "code": pspec.code(a.incremental_id),
                    "name": a.name,
                    "rto_reference": a.rto_reference,
                    "rto_outside": a.rto_outside,
                    "windows": a.critical_windows or [],
                    "in_critical_window": in_critical_window(a.critical_windows, now),
                    "own_criticality": a.own_criticality or None,
                    "via": [],
                },
            )
            e["via"].append(
                {
                    "id": str(sid),
                    "code": sspec.code(systems[sid].incremental_id),
                    "name": systems[sid].name,
                }
            )
    rows = sorted(
        acts.values(),
        key=lambda x: (x["rto_reference"] is None, x["rto_reference"] or 0, x["code"]),
    )
    return {
        "systems": [
            {"id": str(s.pk), "code": sspec.code(s.incremental_id), "name": s.name}
            for s in systems.values()
        ],
        "activities": rows,
        "now": now.isoformat(),
    }
