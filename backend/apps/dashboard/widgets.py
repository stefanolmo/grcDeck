"""Widget della Dashboard (§14). Solo letture: ogni widget usa gli stessi permessi e lo stesso ambito dati del modulo da cui legge,
quindi la Dashboard non mostra mai nulla che l'utente non potrebbe aprire. ``None`` = l'utente non vede quel widget."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from apps.entities import scoping
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec

SOON_DAYS = 30
LIST_LIMIT = 8
ACTION_ACTIVE = ("open", "in_progress", "suspended")


class Ctx:
    """Utente e filtri della richiesta: «solo miei» e articolazione (con le sue subordinate)."""

    def __init__(self, user, mine: bool, unit: str | None):
        self.user, self.mine = user, mine
        self.today = timezone.localdate()
        self.unit = unit
        self.unit_ids = scoping._descendants({_uuid(unit)}) if unit else set()

    @staticmethod
    def base(key: str, status_not: str | None = None):
        qs = get_spec(key).model.objects.all()
        return qs.exclude(status=status_not) if status_not else qs

    def qs(self, key: str, base=None, *, unit=True, mine=True):
        """Elementi di ``key`` visibili all'utente, con i filtri della Dashboard dove hanno senso. Ritorna (queryset, unit_applied)."""
        spec = get_spec(key)
        qs = scoping.restrict(
            base if base is not None else spec.model.objects.all(), spec, self.user, "view"
        )
        applied = False
        if unit and self.unit_ids and (spec.unit_connection or spec.unit_self):
            qs, applied = qs.filter(scoping._unit_members(spec, self.unit_ids)), True
        if mine and self.mine:
            cond = Q(responsible_users=self.user)
            for name in spec.assigned_fields:
                cond |= Q(**{f"{name}_id": self.user.pk})
            qs = qs.filter(cond).distinct()
        return qs, applied


def _uuid(v):
    import uuid

    try:
        return uuid.UUID(str(v))
    except ValueError:
        from apps.core.exceptions import ApiError

        raise ApiError("invalid_filter", 400, field="unit") from None


def group(key: str, items: list[dict], total: int, link: str, **extra) -> dict:
    return {"key": key, "count": total, "items": items[:LIST_LIMIT], "link": link, **extra}


# --- scadenze ---------------------------------------------------------------------------------------------------------------------------
def deadlines(ctx: Ctx) -> dict | None:
    u, today = ctx.user, ctx.today
    soon = today + timedelta(days=SOON_DAYS)
    groups: list[dict] = []

    if u.can("incident_notification", "view") and u.can("incident", "view"):
        from apps.incidents import services as isv
        from apps.incidents.models import IncidentNotification
        from apps.incidents.views import _notification_row

        inc_qs, _ = ctx.qs("incident", Ctx.base("incident", status_not="closed"), unit=False)
        catalog = {i.code: i for i in isv.steps()}
        ispec = get_spec("incident")
        now = timezone.now()
        rows = []
        for n in IncidentNotification.objects.filter(
            status="to_send", incident__in=inc_qs
        ).select_related("incident"):
            r = _notification_row(n, catalog, now)
            r["incident_name"], r["incident_code"] = (
                n.incident.name,
                ispec.code(n.incident.incremental_id),
            )
            rows.append(r)
        rows.sort(key=lambda r: (r["remaining_seconds"] is None, r["remaining_seconds"] or 0))
        if rows:  # sempre in cima, solo se ce ne sono
            groups.append(
                {
                    "key": "incident_notifications",
                    "count": len(rows),
                    "pinned": True,
                    "link": "/incidents/deadlines",
                    "unit_ignored": ctx.unit is not None,
                    "items": [
                        {
                            "id": r["incident"],
                            "label": f"{r['incident_code']} {r['incident_name']}",
                            "step": r["step"],
                            "label_obj": r["label"],
                            "due_at": r["due_at"],
                            "window_start": r["window_start"],
                            "overdue": r["overdue"],
                            "remaining_seconds": r["remaining_seconds"],
                            "path": f"/incidents/incidents?open={r['incident']}",
                        }
                        for r in rows[:LIST_LIMIT]
                    ],
                }
            )

    if u.can("action", "view"):
        spec = get_spec("action")
        base = spec.model.objects.filter(status__in=ACTION_ACTIVE, due_date__isnull=False)
        qs, applied = ctx.qs("action", base)
        for key, cond, link in (
            (
                "actions_overdue",
                Q(due_date__lt=today),
                f"/tasks/actions?view=list&f.status__in={','.join(ACTION_ACTIVE)}&f.due_date__lte={(today - timedelta(days=1)).isoformat()}",
            ),
            (
                "actions_soon",
                Q(due_date__gte=today, due_date__lte=soon),
                f"/tasks/actions?view=list&f.status__in={','.join(ACTION_ACTIVE)}&f.due_date__gte={today.isoformat()}&f.due_date__lte={soon.isoformat()}",
            ),
        ):
            sub = qs.filter(cond).order_by("due_date", "incremental_id")
            items = [
                {
                    "id": str(a.pk),
                    "label": f"{spec.code(a.incremental_id)} {a.name}",
                    "date": a.due_date,
                    "path": f"/tasks/actions?open={a.pk}",
                }
                for a in sub[:LIST_LIMIT]
            ]
            groups.append(
                group(
                    key,
                    items,
                    sub.count(),
                    _with(link, ctx, "assigned_to", True),
                    unit_applied=applied,
                )
            )

    if u.can("document", "view"):
        spec = get_spec("document")
        base = spec.model.objects.exclude(status="withdrawn").filter(next_review_date__isnull=False)
        qs, applied = ctx.qs("document", base)
        for key, cond in (
            ("documents_review_overdue", Q(next_review_date__lt=today)),
            ("documents_review_soon", Q(next_review_date__gte=today, next_review_date__lte=soon)),
        ):
            sub = qs.filter(cond).order_by("next_review_date")
            items = [
                {
                    "id": str(d.pk),
                    "label": f"{d.code} {d.name}",
                    "date": d.next_review_date,
                    "path": f"/policies/documents?open={d.pk}",
                }
                for d in sub[:LIST_LIMIT]
            ]
            link = (
                f"/policies/documents?f.next_review_date__lte={(today - timedelta(days=1)).isoformat()}"
                if key.endswith("overdue")
                else f"/policies/documents?f.next_review_date__gte={today.isoformat()}&f.next_review_date__lte={soon.isoformat()}"
            )
            groups.append(
                group(
                    key,
                    items,
                    sub.count(),
                    _with(link, ctx, "assigned_to", True),
                    unit_applied=applied,
                )
            )

    if u.can("document_version", "view") and u.can("document", "view"):
        from apps.policies.models import Acknowledgement

        dspec = get_spec("document")
        docs, applied = ctx.qs(
            "document",
            dspec.model.objects.filter(status="published", current_version__isnull=False),
        )
        pending = Counter(
            Acknowledgement.objects.filter(
                version__document__in=docs,
                version_id__in=[d.current_version_id for d in docs],
                acknowledged_at__isnull=True,
                cancelled_at__isnull=True,
            ).values_list("version__document_id", flat=True)
        )
        by_id = {d.pk: d for d in docs}
        ordered = sorted(pending.items(), key=lambda kv: -kv[1])
        items = [
            {
                "id": str(k),
                "label": f"{by_id[k].code} {by_id[k].name}",
                "count": n,
                "path": f"/policies/documents?open={k}",
            }
            for k, n in ordered[:LIST_LIMIT]
        ]
        groups.append(
            group(
                "acknowledgements_missing",
                items,
                sum(pending.values()),
                "/policies/documents",
                unit_applied=applied,
                documents=len(pending),
            )
        )

    if u.can("finding", "view"):
        spec = get_spec("finding")
        qs, applied = ctx.qs(
            "finding",
            spec.model.objects.filter(
                status__in=("open", "in_remediation"), due_date__isnull=False
            ),
        )
        states = "open,in_remediation"
        for key, cond, link in (
            (
                "findings_overdue",
                Q(due_date__lt=today),
                f"/audit/findings?f.status__in={states}&f.due_date__lte={(today - timedelta(days=1)).isoformat()}",
            ),
            (
                "findings_soon",
                Q(due_date__gte=today, due_date__lte=soon),
                f"/audit/findings?f.status__in={states}&f.due_date__gte={today.isoformat()}&f.due_date__lte={soon.isoformat()}",
            ),
        ):
            sub = qs.filter(cond).order_by("due_date", "incremental_id")
            items = [
                {
                    "id": str(f.pk),
                    "label": f"{spec.code(f.incremental_id)} {f.name}",
                    "date": f.due_date,
                    "path": f"/audit/findings?open={f.pk}",
                }
                for f in sub[:LIST_LIMIT]
            ]
            groups.append(
                group(
                    key,
                    items,
                    sub.count(),
                    _with(link, ctx, "assigned_to", True),
                    unit_applied=applied,
                )
            )

    if u.can("data_subject_request", "view"):
        spec = get_spec("data_subject_request")
        qs, applied = ctx.qs(
            "data_subject_request",
            spec.model.objects.filter(
                status__in=("received", "in_progress"), due_date__isnull=False
            ),
        )
        states = "received,in_progress"
        for key, cond, link in (
            (
                "requests_overdue",
                Q(due_date__lt=today),
                f"/privacy/requests?f.status__in={states}&f.due_date__lte={(today - timedelta(days=1)).isoformat()}",
            ),
            (
                "requests_soon",
                Q(due_date__gte=today, due_date__lte=soon),
                f"/privacy/requests?f.status__in={states}&f.due_date__gte={today.isoformat()}&f.due_date__lte={soon.isoformat()}",
            ),
        ):
            sub = qs.filter(cond).order_by("due_date", "incremental_id")
            items = [
                {
                    "id": str(r.pk),
                    "label": f"{spec.code(r.incremental_id)} {r.name}",
                    "date": r.due_date,
                    "path": f"/privacy/requests?open={r.pk}",
                }
                for r in sub[:LIST_LIMIT]
            ]
            groups.append(
                group(
                    key,
                    items,
                    sub.count(),
                    _with(link, ctx, "assigned_to", True),
                    unit_applied=applied,
                )
            )

    if u.can("bia_campaign", "view"):
        spec = get_spec("bia_campaign")
        qs, _ = ctx.qs(
            "bia_campaign",
            spec.model.objects.filter(
                status="in_progress", due_date__isnull=False, due_date__lte=soon
            ),
            unit=False,
        )
        items = []
        for c in qs.order_by("due_date")[:LIST_LIMIT]:
            pending = c.records.filter(superseded=False).exclude(status="validated").count()
            items.append(
                {
                    "id": str(c.pk),
                    "label": f"{c.code} · {pending}/{c.records.filter(superseded=False).count()}",
                    "date": c.due_date,
                    "path": f"/bcm/campaigns/{c.pk}?tab=records",
                }
            )
        groups.append(group("bia_due", items, qs.count(), "/bcm/campaigns?f.status=in_progress"))
    if u.can("continuity_plan", "view"):
        spec = get_spec("continuity_plan")
        qs, _ = ctx.qs(
            "continuity_plan",
            spec.model.objects.filter(
                status="current", next_test_date__isnull=False, next_test_date__lte=soon
            ),
            unit=False,
        )
        sub = qs.order_by("next_test_date", "incremental_id")
        items = [
            {
                "id": str(p.pk),
                "label": f"{spec.code(p.incremental_id)} {p.name}",
                "date": p.next_test_date,
                "path": f"/bcm/plans?open={p.pk}",
            }
            for p in sub[:LIST_LIMIT]
        ]
        groups.append(group("plans_test_due", items, sub.count(), "/bcm/plans?f.status=current"))
    if u.can("continuity_test", "view"):
        spec = get_spec("continuity_test")
        qs, _ = ctx.qs(
            "continuity_test",
            spec.model.objects.filter(
                status="planned", planned_date__isnull=False, planned_date__lte=soon
            ),
            unit=False,
        )
        sub = qs.order_by("planned_date", "incremental_id")
        items = [
            {
                "id": str(t.pk),
                "label": t.code,
                "date": t.planned_date,
                "path": f"/bcm/tests?open={t.pk}",
            }
            for t in sub[:LIST_LIMIT]
        ]
        groups.append(group("tests_soon", items, sub.count(), "/bcm/tests?f.status=planned"))

    if u.can("contract", "view"):
        spec = get_spec("contract")
        qs, _ = ctx.qs("contract", spec.model.objects.exclude(supply_status="cessata"), unit=False)
        rows = []
        for c in qs:
            raw = (c.custom_fields or {}).get("end_date")
            try:
                end = date.fromisoformat(str(raw)[:10]) if raw else None
            except ValueError:
                end = None
            if end and today <= end <= soon:
                rows.append((end, c))
        rows.sort(key=lambda r: r[0])
        items = [
            {
                "id": str(c.pk),
                "label": f"{spec.code(c.incremental_id)} {c.name}",
                "date": e,
                "path": f"/suppliers/supply?open={c.pk}",
            }
            for e, c in rows[:LIST_LIMIT]
        ]
        groups.append(
            group(
                "contracts_ending",
                items,
                len(rows),
                "/suppliers/supply",
                unit_ignored=ctx.unit is not None,
            )
        )

    if u.can("assessment_instance", "view"):
        from apps.suppliers.models import AssessmentInstance

        spec = get_spec("assessment_instance")
        base = AssessmentInstance.objects.filter(
            status__in=("sent", "in_progress", "rejected"), due_date__lt=today
        )
        qs, _ = ctx.qs("assessment_instance", base, unit=False)
        qs = qs.order_by("due_date")
        items = [
            {
                "id": str(a.pk),
                "label": f"{spec.code(a.incremental_id)} {a.name}",
                "date": a.due_date,
                "path": f"/suppliers/assessments?open={a.pk}",
            }
            for a in qs[:LIST_LIMIT]
        ]
        link = f"/suppliers/assessments?f.status__in=sent,in_progress,rejected&f.due_date__lte={(today - timedelta(days=1)).isoformat()}"
        groups.append(
            group(
                "assessments_late",
                items,
                qs.count(),
                _with(link, ctx, "assigned_to"),
                unit_ignored=ctx.unit is not None,
            )
        )

    return {"groups": groups, "soon_days": SOON_DAYS} if groups else None


def _with(link: str, ctx: Ctx, mine_param: str | None = None, unit_param: bool = False) -> str:
    """Aggiunge ai link i filtri attivi (solo miei, articolazione) dove l'elenco di destinazione li capisce.
    ``mine_param`` = «assigned_to» (=me) oppure «responsible» (= id dell'utente)."""
    sep = "&" if "?" in link else "?"
    extra = []
    if ctx.mine and mine_param:
        extra.append(f"{mine_param}={'me' if mine_param == 'assigned_to' else ctx.user.pk}")
    if ctx.unit and unit_param:
        extra.append(f"unit_id={ctx.unit}")
    return link + (sep + "&".join(extra) if extra else "")


# --- indicatori ------------------------------------------------------------------------------------------------------------------------------
def counters(ctx: Ctx) -> dict | None:
    u, today = ctx.user, ctx.today
    out = []
    if u.can("incident", "view"):
        qs, _ = ctx.qs("incident", Ctx.base("incident", status_not="closed"), unit=False)
        out.append(
            {
                "key": "incidents_open",
                "count": qs.count(),
                "link": _with(
                    "/incidents/incidents?f.status__in=new,in_evaluation,in_handling,resolved",
                    ctx,
                    "responsible=" if False else None,
                ),
            }
        )
    if u.can("assessment_instance", "view"):
        from apps.suppliers.models import OPEN_STATES

        qs, _ = ctx.qs(
            "assessment_instance",
            get_spec("assessment_instance").model.objects.filter(status__in=OPEN_STATES),
            unit=False,
        )
        out.append(
            {
                "key": "assessments_open",
                "count": qs.count(),
                "link": f"/suppliers/assessments?f.status__in={','.join(OPEN_STATES)}",
            }
        )
    if u.can("bia_record", "view"):
        qs, _ = ctx.qs(
            "bia_record",
            get_spec("bia_record")
            .model.objects.filter(campaign__status="in_progress", superseded=False)
            .exclude(status="validated"),
            unit=True,
        )
        out.append(
            {
                "key": "bia_records_open",
                "count": qs.count(),
                "link": _with("/bcm/campaigns", ctx, "assigned_to"),
            }
        )
    if u.can("continuity_plan", "view"):
        qs, _ = ctx.qs(
            "continuity_plan",
            get_spec("continuity_plan").model.objects.filter(
                status="current", next_test_date__lte=today + timedelta(days=30)
            ),
            unit=False,
        )
        out.append(
            {"key": "plans_to_test", "count": qs.count(), "link": "/bcm/plans?f.status=current"}
        )
    if u.can("data_breach", "view"):
        qs, _ = ctx.qs(
            "data_breach",
            get_spec("data_breach").model.objects.filter(
                status__in=("detected", "in_evaluation", "notified", "not_notified")
            ),
            unit=False,
        )
        out.append(
            {
                "key": "breaches_open",
                "count": qs.count(),
                "link": _with(
                    "/privacy/breaches?f.status__in=detected,in_evaluation,notified,not_notified",
                    ctx,
                    "assigned_to",
                ),
            }
        )
    if u.can("data_subject_request", "view"):
        qs, _ = ctx.qs(
            "data_subject_request",
            get_spec("data_subject_request").model.objects.filter(
                status__in=("received", "in_progress")
            ),
        )
        out.append(
            {
                "key": "requests_open",
                "count": qs.count(),
                "link": _with(
                    "/privacy/requests?f.status__in=received,in_progress", ctx, "assigned_to", True
                ),
            }
        )
    if u.can("finding", "view"):
        qs, _ = ctx.qs(
            "finding",
            get_spec("finding").model.objects.filter(status__in=("open", "in_remediation")),
        )
        out.append(
            {
                "key": "findings_open",
                "count": qs.count(),
                "link": _with(
                    "/audit/findings?f.status__in=open,in_remediation", ctx, "assigned_to", True
                ),
            }
        )
    if u.can("action", "view"):
        qs = scoping.restrict(
            get_spec("action").model.objects.filter(assignee=u, status__in=ACTION_ACTIVE),
            get_spec("action"),
            u,
            "view",
        )
        out.append(
            {
                "key": "my_actions",
                "count": qs.count(),
                "link": f"/tasks/actions?view=list&assigned_to=me&f.status__in={','.join(ACTION_ACTIVE)}",
            }
        )
    return {"items": out} if out else None


# --- rischi ----------------------------------------------------------------------------------------------------------------------------------------
def risks(ctx: Ctx, campaign_id: str | None) -> dict | None:
    u = ctx.user
    if not (u.can("risk_campaign", "view") and u.can("risk_assessment", "view")):
        return None
    from apps.risk import services as risk
    from apps.risk.models import RiskCampaign, TreatmentItem, TreatmentPlan

    cspec = get_spec("risk_campaign")
    visible = scoping.restrict(RiskCampaign.objects.all(), cspec, u, "view").order_by(
        "-year", "-created_at"
    )
    camps = list(visible)
    if not camps:
        return {"campaigns": [], "campaign": None}
    chosen = None
    if campaign_id:
        chosen = next((c for c in camps if str(c.pk) == campaign_id), None)
    if chosen is None:
        chosen = next((c for c in camps if c.status in ("in_progress", "plan_submitted")), camps[0])
    snap = risk.snap_of(chosen)
    applicable = [
        a
        for a in risk.active_assessments(chosen)
        if a.applicability == "applicable" and a.status != "to_evaluate"
    ]
    plan = (
        TreatmentPlan.objects.filter(campaign=chosen)
        .exclude(status="superseded")
        .order_by("-revision")
        .first()
    )
    items = list(TreatmentItem.objects.filter(plan=plan)) if plan else []

    def cells(pairs):
        return [
            {"probability": p, "impact": i, "count": n}
            for (p, i), n in Counter(pairs).items()
            if p and i
        ]

    band_order = [b["code"] for b in snap["risk_bands"]]
    by_band = Counter(a.current_band for a in applicable if a.current_band)
    by_group: dict = {}
    for a in applicable:
        by_group.setdefault(a.group.group if a.group_id else "GME", Counter())[a.current_band] += 1
    top = sorted(
        (a for a in applicable if a.current_score is not None),
        key=lambda a: (-a.current_score, a.scenario.code, a.pk),
    )[:10]
    # avanzamento del piano: righe e misure (azioni collegate) completate
    prog = {
        "items": len(items),
        "items_with_measures": 0,
        "measures": 0,
        "completed": 0,
        "verified": 0,
        "plan_status": plan.status if plan else None,
    }
    if items:
        d = ConnectionDefinition.objects.filter(name="treatment-item-action").first()
        links = (
            list(Connection.objects.filter(definition=d, from_id__in=[i.pk for i in items]))
            if d
            else []
        )
        aspec = get_spec("action")
        acts_qs = aspec.model.objects.filter(pk__in={c.to_id for c in links})
        if ctx.mine:
            acts_qs = acts_qs.filter(Q(assignee=u) | Q(responsible_users=u)).distinct()
        acts = {a.pk: a for a in acts_qs}
        linked = {c.from_id for c in links if c.to_id in acts}
        prog["items_with_measures"] = len(linked)
        prog["measures"] = len(acts)
        prog["completed"] = sum(1 for a in acts.values() if a.status in ("completed", "verified"))
        prog["verified"] = sum(1 for a in acts.values() if a.status == "verified")
    return {
        "campaigns": [
            {"id": str(c.pk), "name": c.name, "status": c.status, "year": c.year} for c in camps
        ],
        "campaign": {
            "id": str(chosen.pk),
            "name": chosen.name,
            "status": chosen.status,
            "year": chosen.year,
        },
        "scales": {
            "probability": snap["probability_scale"],
            "impact": snap["impact_scale"],
            "bands": snap["risk_bands"],
            "threshold": snap["threshold"],
        },
        "inherent": cells((a.inherent_probability, a.inherent_impact) for a in applicable),
        "current": cells((a.current_probability, a.current_impact) for a in applicable),
        "expected": cells((i.expected_probability, i.expected_impact) for i in items),
        "bands": [{"code": b, "count": by_band.get(b, 0)} for b in band_order],
        "by_group": [
            {
                "group": g,
                "bands": [{"code": b, "count": c.get(b, 0)} for b in band_order],
                "total": sum(c.values()),
            }
            for g, c in sorted(by_group.items())
        ],
        "top": [
            {
                "id": str(a.pk),
                "scenario": a.scenario.code,
                "name": a.scenario.name,
                "group": a.group.group if a.group_id else "GME",
                "score": a.current_score,
                "band": a.current_band,
                "label": risk.label(snap, "risk_bands", a.current_band),
            }
            for a in top
        ],
        "progress": prog,
        "assessed": len(applicable),
        "mine_note": ctx.mine,
        "unit_ignored": ctx.unit is not None,
        "link": f"/risk/campaigns/{chosen.pk}",
    }


# --- conformità ----------------------------------------------------------------------------------------------------------------------------------
def compliance(ctx: Ctx) -> dict | None:
    u = ctx.user
    if not u.can("requirement", "view"):
        return None
    from apps.compliance import calculations
    from apps.compliance.models import (
        Framework,
        Requirement,
        RequirementException,
        RequirementStatus,
    )
    from apps.compliance.views import weights as state_weights

    w = state_weights()
    sspec = get_spec("requirement_status")
    st_qs, applied = (
        ctx.qs("requirement_status", RequirementStatus.objects.all())
        if u.can("requirement_status", "view")
        else (RequirementStatus.objects.none(), False)
    )
    states = {s.requirement_id: s.state for s in st_qs}
    frameworks = []
    not_impl = Counter()
    for fw in Framework.objects.filter(active=True).order_by("name"):
        reqs = list(Requirement.objects.filter(framework=fw, status_obsolete=False))
        rows = [
            {
                "id": str(r.pk),
                "name": r.name,
                "function": r.function,
                "category": r.category,
                "measure": r.measure,
                "point": r.point,
                "state": states.get(r.pk),
            }
            for r in reqs
        ]
        tree = calculations.build_tree(rows, w)
        frameworks.append(
            {
                "id": str(fw.pk),
                "name": fw.name,
                "summary": calculations.weighted_summary([r["state"] for r in rows], w),
                "functions": [
                    {
                        "code": n["code"],
                        "percentage": n["percentage"],
                        "total": n["total"],
                        "assessed": n["assessed"],
                        "not_assessed": n["not_assessed"],
                    }
                    for n in tree
                ],
                "link": f"/compliance/requirements?view=tree&framework={fw.pk}",
            }
        )
        for r in rows:
            if r["state"] == "non_attuato":
                not_impl[(fw.name, r["function"], r["category"])] += 1
    # Beni ICT: requisiti con ambito «sistemi qualificati»
    ict_reqs = list(Requirement.objects.filter(scope="qualified_systems", status_obsolete=False))
    ict = calculations.weighted_summary([states.get(r.pk) for r in ict_reqs], w)
    exc = RequirementException.objects.filter(status__in=st_qs).count()
    sys_count = 0
    if u.can("system", "view"):
        quals = {q for r in ict_reqs for q in r.scope_qualifications}
        sq, _ = ctx.qs("system", get_spec("system").model.objects.all())
        sys_count = sum(1 for s in sq if set(s.regulatory_qualifications) & quals)
    top_cat = sorted(not_impl.items(), key=lambda kv: (-kv[1], kv[0]))[:12]
    return {
        "frameworks": frameworks,
        "not_implemented": [
            {"framework": f, "function": fn, "category": c, "count": n} for (f, fn, c), n in top_cat
        ],
        "not_implemented_total": sum(not_impl.values()),
        "ict": {
            "requirements": len(ict_reqs),
            "summary": ict,
            "systems": sys_count,
            "link": "/compliance/requirements?view=ict",
        },
        "exceptions_open": exc,
        "unit_applied": applied,
        "mine_ignored": ctx.mine,
        "spec": sspec.key,
    }
