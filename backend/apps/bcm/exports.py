"""Export Excel della BIA (§12.3): matrice d'impatto per area, schede, sistemi (§12.6ter) ed elenco attività con macro-aree."""

from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Font

from apps.catalogs import queries
from apps.entities import scoping
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec

from . import analysis, derived
from .models import BiaCampaign

# Intestazioni del riepilogo per sistema: da riprodurre esattamente (§12.6ter). La prima colonna identifica il sistema.
SYSTEM_HEADERS = [
    "Sistema informativo e di rete",
    "Sotto-processo",
    "Numero processi che richiedono la disponibilità del sistema informativo e di rete",
    "RTO minimo in fascia oraria critica",
    "RPO",
    "Livello criticità del sistema informativo e di rete",
    "Sistema informativo e di rete rilevante ai fini del PSNC",
    "Sistema informativo e di rete rilevante ai fini della direttiva NIS 2",
    "Massima categoria di rilevanza delle attività e/o dei servizi serviti",
    "Livello dei requisiti di mitigazione NIS applicabili",
]


def _label(catalog: str):
    items = {i.code: i for i in queries.items(catalog, active_only=False)}

    def lab(code):
        if not code:
            return ""
        i = items.get(code)
        return (i.labels.get("it") or i.labels.get("en") or code) if i else code

    return lab


def _sheet(wb, title, headers, rows, first=False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title[:31]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    for i in range(1, len(headers) + 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = 26
    ws.freeze_panes = "A2"
    return ws


def _path(activity, by_pk) -> list[str]:
    out, cur = [], activity
    while cur is not None:
        out.append(cur.name)
        cur = by_pk.get(cur.parent_id)
    return list(reversed(out))


def _levels_up_to_3(path: list[str]) -> list[str]:
    return (path + ["", "", ""])[:3]


def _record_systems(rec_pk) -> list[str]:
    d = ConnectionDefinition.objects.filter(name="bia-record-system").first()
    if d is None:
        return []
    ids = list(
        Connection.objects.filter(definition=d, from_id=rec_pk).values_list("to_id", flat=True)
    )
    sspec = get_spec("system")
    return [
        f"{sspec.code(s.incremental_id)} {s.name}" for s in sspec.model.objects.filter(pk__in=ids)
    ]


def windows_text(windows) -> str:
    days = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
    return "; ".join(
        f"{w.get('label', '')}: {','.join(days[d] for d in w.get('weekdays', []))} {w.get('time_from')}-{w.get('time_to')}"
        f"{' (' + w['date_from'] + '→' + w['date_to'] + ')' if w.get('date_from') else ''} — RTO {analysis.format_minutes(w.get('rto'))}"
        for w in windows or []
    )


def campaign_workbook(campaign: BiaCampaign, unit_id=None, user=None) -> Workbook:
    pspec = get_spec("process")
    bands = derived.bands()
    band_items = {i.code: i for i in queries.items("unavailability_bands", active_only=False)}
    bia, cat, mac, reg = (
        _label("bia_scale"),
        _label("relevance_categories"),
        _label("nis_macro_areas"),
        _label("specific_regulations"),
    )
    by_pk = {a.pk: a for a in pspec.model.objects.all()}
    recs = (
        campaign.records.filter(superseded=False)
        .select_related("activity", "owner_unit", "owner")
        .order_by("owner_unit__name", "activity__incremental_id")
    )
    if unit_id:
        units = scoping._descendants({unit_id}) | {unit_id}
        recs = recs.filter(owner_unit_id__in=units)
    wb = Workbook()
    head = ["Codice", "Livello I", "Livello II", "Livello III", "Area / direzione", "Responsabile"]
    _sheet(
        wb,
        "Matrice d'impatto",
        head
        + [
            f"Impatto: {(band_items[b['code']].labels.get('it') if b['code'] in band_items else b['code'])}"
            for b in bands
        ],
        [
            [
                pspec.code(r.activity.incremental_id),
                *_levels_up_to_3(_path(r.activity, by_pk)),
                r.owner_unit.name if r.owner_unit_id else "",
                (r.owner.full_name or r.owner.email) if r.owner_id else "",
                *[bia((r.impact_table or {}).get(b["code"])) for b in bands],
            ]
            for r in recs
        ],
        first=True,
    )
    _sheet(
        wb,
        "Schede BIA",
        head
        + [
            "Stato",
            "SL omogenei",
            "RTO unico",
            "RTO fuori fascia",
            "RTO di riferimento",
            "RPO",
            "Fasce orarie critiche",
            "Macro-aree",
            "Normative specifiche",
            "Sistemi",
            "Altre dipendenze",
            "Note",
        ],
        [
            [
                pspec.code(r.activity.incremental_id),
                *_levels_up_to_3(_path(r.activity, by_pk)),
                r.owner_unit.name if r.owner_unit_id else "",
                (r.owner.full_name or r.owner.email) if r.owner_id else "",
                r.status,
                "sì" if r.sl_homogeneous else "no",
                analysis.format_minutes(r.rto_single),
                analysis.format_minutes(r.rto_outside),
                analysis.format_minutes(r.rto_reference),
                analysis.format_minutes(r.rpo),
                windows_text(r.critical_windows),
                "; ".join(
                    f"{mac(m['macro_area'])} ({cat(m.get('category'))})"
                    if m.get("category")
                    else mac(m["macro_area"])
                    for m in r.nis_macro_areas or []
                ),
                "; ".join(reg(x) for x in r.specific_regulations or []),
                "; ".join(_record_systems(r.pk)),
                r.other_dependencies,
                r.notes,
            ]
            for r in recs
        ],
    )
    systems = analysis.campaign_systems(campaign)["results"]
    _sheet(
        wb,
        "Sistemi",
        SYSTEM_HEADERS,
        [
            [
                f"{s['code']} {s['name']}",
                "; ".join(f"{a['code']} {a['name']}" for a in s["served"]),
                len(s["served"]),
                analysis.format_minutes(s["rto_min"]),
                analysis.format_minutes(s["rpo_min"]),
                bia(s["criticality"]),
                "Sì" if s["psnc"] else "No",
                "Sì" if s["nis2"] else "No",
                cat(s["relevance_category"]),
                _cumulative(s["mitigation_level"]),
            ]
            for s in systems
        ],
    )
    return wb


def _cumulative(level) -> str:
    order = [i.code for i in queries.items("mitigation_levels", active_only=False)]
    if level not in order:
        return ""
    return "+".join(order[: order.index(level) + 1])


def macro_areas_workbook() -> Workbook:
    """Elenco attività e servizi con macro-aree, per le comunicazioni ad ACN (§12.11)."""
    pspec = get_spec("process")
    by_pk = {a.pk: a for a in pspec.model.objects.all()}
    mac, cat = _label("nis_macro_areas"), _label("relevance_categories")
    defaults = {
        i.code: i.data.get("relevance_category")
        for i in queries.items("nis_macro_areas", active_only=False)
    }
    rows = []
    for a in pspec.model.objects.filter(is_leaf=True, status="attiva").order_by("incremental_id"):
        path = _levels_up_to_3(_path(a, by_pk))
        for m in a.nis_macro_areas or [{}]:
            rows.append(
                [
                    pspec.code(a.incremental_id),
                    *path,
                    a.owner_unit.name if a.owner_unit_id else "",
                    mac(m.get("macro_area")),
                    cat(m.get("category") or defaults.get(m.get("macro_area"))),
                ]
            )
    wb = Workbook()
    _sheet(
        wb,
        "Attività e servizi",
        [
            "Codice",
            "Livello I",
            "Livello II",
            "Livello III",
            "Area / direzione",
            "Macro-area",
            "Categoria di rilevanza",
        ],
        rows,
        first=True,
    )
    return wb
