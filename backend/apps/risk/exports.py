"""Export Excel delle fasi della procedura (tabelle di ``riferimenti/02…08``)."""

from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Font

from . import services as risk
from .models import CampaignGroup, CampaignSystem, RiskAssessment, TreatmentItem, TreatmentPlan

PHASES = ("1-2", "3", "4", "5", "6", "7")


def _sheet(wb, title, headers, rows):
    ws = wb.active
    ws.title = title[:31]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    for i, h in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(14, min(48, len(str(h)) + 6))
    ws.freeze_panes = "A2"
    return ws


def _systems(c):
    return list(CampaignSystem.objects.filter(campaign=c, included=True).order_by("incremental_id"))


def build(c, phase: str):
    if phase not in PHASES:
        return None
    snap = risk.snap_of(c)
    lab = lambda cat, code: risk.label(snap, cat, code)  # noqa: E731
    wb = Workbook()
    if phase == "1-2":
        _sheet(
            wb,
            "Fasi 1-2",
            [
                "ID",
                "Sistema informativo e di rete",
                "Tipologia",
                "Criticità BIA",
                "Qualificazione regolamentare",
                "Note",
            ],
            [
                [
                    f"SYS-{s.system.incremental_id:03d}" if s.system_id else "",
                    s.name,
                    s.system_type,
                    lab("bia_scale", s.bia_criticality),
                    ", ".join(
                        lab("regulatory_qualifications", q) for q in s.regulatory_qualifications
                    ),
                    s.notes,
                ]
                for s in _systems(c)
            ],
        )
    elif phase == "3":
        factors = [f["code"] for f in snap["context_factors"]]
        _sheet(
            wb,
            "Fase 3",
            ["ID", "Sistema", *[lab("context_factors", f) for f in factors]],
            [
                [
                    f"SYS-{s.system.incremental_id:03d}" if s.system_id else "",
                    s.name,
                    *["X" if f in s.context_factors else "" for f in factors],
                ]
                for s in _systems(c)
            ],
        )
    elif phase == "4":
        rows = []
        for g in CampaignGroup.objects.filter(campaign=c).order_by("group"):
            syss = [s for s in _systems(c) if s.group == g.group]
            rows.append(
                [
                    g.group,
                    lab("homogeneous_groups", g.group),
                    "\n".join(
                        f"SYS-{s.system.incremental_id:03d}" if s.system_id else s.name
                        for s in syss
                    ),
                    g.characterizing_factors,
                    "\n".join(
                        f"{s.name}: {s.exceptions_notes}" for s in syss if s.exceptions_notes
                    ),
                ]
            )
        _sheet(
            wb,
            "Fase 4",
            [
                "ID gruppo",
                "Denominazione",
                "Sistemi informativi e di rete inclusi",
                "Fattori caratterizzanti",
                "Eccezioni / specificità note",
            ],
            rows,
        )
    elif phase == "5":
        groups = list(CampaignGroup.objects.filter(campaign=c).order_by("group"))
        by = {
            (a.scenario_id, a.group.group if a.group_id else "GME"): a
            for a in RiskAssessment.objects.filter(campaign=c).select_related("scenario", "group")
        }
        scs = sorted({a.scenario for a in by.values()}, key=lambda s: s.code)
        _sheet(
            wb,
            "Fase 5",
            ["Rischio", "Descrizione", *[g.group for g in groups], "GME"],
            [
                [
                    s.code,
                    s.name,
                    *[_app(by.get((s.pk, g.group))) for g in groups],
                    _app(by.get((s.pk, "GME"))),
                ]
                for s in scs
            ],
        )
    elif phase == "6":
        _sheet(
            wb,
            "Fase 6",
            [
                "Gruppo",
                "Rischio",
                "Descrizione",
                "Applicabilità",
                "Probabilità",
                "Impatto",
                "Punteggio inerente",
                "Fascia inerente",
                "Probabilità attuale",
                "Impatto attuale",
                "Rischio residuo attuale",
                "Fascia attuale",
                "Sopra soglia",
                "Stato",
            ],
            [
                [
                    a.group.group if a.group_id else "GME",
                    a.scenario.code,
                    a.scenario.name,
                    a.applicability,
                    lab("probability_scale", a.inherent_probability),
                    lab("impact_scale", a.inherent_impact),
                    a.inherent_score,
                    lab("risk_bands", a.inherent_band),
                    lab("probability_scale", a.current_probability),
                    lab("impact_scale", a.current_impact),
                    a.current_score,
                    lab("risk_bands", a.current_band),
                    "sì" if a.above_threshold else "no",
                    a.status,
                ]
                for a in risk.active_assessments(c)
            ],
        )
    else:
        plan = (
            TreatmentPlan.objects.filter(campaign=c)
            .exclude(status="superseded")
            .order_by("-revision")
            .first()
        )
        items = (
            list(
                TreatmentItem.objects.filter(plan=plan)
                .select_related("assessment__scenario", "assessment__group")
                .order_by("priority_rank")
            )
            if plan
            else []
        )
        rows = []
        for i in items:
            owners, actions = risk.item_links(i)
            from apps.entities.registry import get_spec

            org = get_spec("organization").model.objects.filter(pk__in=owners)
            act = get_spec("action")
            acts = act.model.objects.filter(pk__in=actions)
            rows.append(
                [
                    i.priority_rank,
                    i.name,
                    i.current_score,
                    lab("risk_bands", i.current_band),
                    lab("treatment_options", i.option),
                    "\n".join(f"{act.code(a.incremental_id)} {a.name}" for a in acts),
                    ", ".join(o.name for o in org),
                    i.expected_score,
                    lab("risk_bands", i.expected_band),
                    i.implementation_date,
                    i.rationale,
                ]
            )
        ws = _sheet(
            wb,
            "Piano",
            [
                "Priorità",
                "Descrizione del rischio",
                "Rischio residuo attuale",
                "Fascia",
                "Opzione di trattamento",
                "Misure di sicurezza ulteriori",
                "Owner",
                "Rischio residuo atteso",
                "Fascia attesa",
                "Data di implementazione",
                "Motivazione",
            ],
            rows,
        )
        summary = wb.create_sheet("Riepilogo")
        summary.append(["Fascia", "Righe"])
        for b in snap["risk_bands"]:
            summary.append(
                [lab("risk_bands", b["code"]), sum(1 for i in items if i.current_band == b["code"])]
            )
        del ws
    return wb


def _app(a) -> str:
    if a is None:
        return ""
    return "sì" if a.applicability == "applicable" else "escluso"
