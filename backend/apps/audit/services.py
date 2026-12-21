"""Audit: checklist, rilievi e azioni di rimedio, proposte sullo stato dei requisiti."""

from __future__ import annotations

from datetime import date

from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.entities import services as entity_services
from apps.entities.models import Connection, ConnectionDefinition, Counter
from apps.entities.registry import get_spec
from apps.notifications.services import notify

from .models import Audit, AuditChecklistItem, Finding

SUGGESTED_STATE = {"major": "non_attuato", "minor": "parzialmente_attuato"}
NEEDS_REMEDIATION = ("major", "minor")


def audit_code(year: int) -> str:
    return f"AUD-{year}-{Counter.next(f'audit:{year}'):02d}"


def audit_year(obj: Audit) -> int:
    d = obj.planned_start or (
        date(obj.program.year, 1, 1) if obj.program_id and obj.program.year else None
    )
    return (d or timezone.localdate()).year


def linked(def_name: str, from_id) -> list:
    d = ConnectionDefinition.objects.filter(name=def_name).first()
    return (
        list(
            Connection.objects.filter(definition=d, from_id=from_id).values_list("to_id", flat=True)
        )
        if d
        else []
    )


# --- azioni di rimedio e stato del rilievo -------------------------------------------------------------------------------------
def finding_actions(finding: Finding):
    return get_spec("action").model.objects.filter(origin_type="finding", origin_id=str(finding.pk))


def active_actions(finding: Finding) -> list:
    return [a for a in finding_actions(finding) if a.status != "cancelled"]


def sync_finding(finding: Finding) -> None:
    """Il rilievo segue le sue azioni: la prima azione lo porta «in rimedio»; se una azione si riapre un rilievo chiuso torna in rimedio."""
    finding.refresh_from_db()
    acts = active_actions(finding)
    spec = get_spec("finding")
    if finding.status == "open" and acts:
        entity_services.set_computed(spec, finding, {"status": "in_remediation"}, note="actions")
    elif finding.status == "closed" and any(a.status != "verified" for a in acts):
        entity_services.set_computed(
            spec, finding, {"status": "in_remediation", "closure_note": ""}, note="actions"
        )


def create_action(user, finding: Finding, title: str, **kw):
    from apps.tasks.actions import create_from_origin

    if not kw.get("due_date") and finding.due_date:
        kw["due_date"] = finding.due_date.isoformat()
    a = create_from_origin(
        user,
        origin_type="finding",
        origin_id=finding.pk,
        title=title,
        action_type="rimedio_audit",
        **kw,
    )
    sync_finding(finding)
    return a


# --- proposta sullo stato del requisito (mai applicata da sola) -------------------------------------------------------------
def propose_requirement_updates(finding: Finding) -> None:
    suggested = SUGGESTED_STATE.get(finding.finding_type)
    if not suggested or finding.status == "closed":
        return
    from apps.compliance.models import RequirementStatus

    spec = get_spec("finding")
    sent = set(finding.proposal_sent_for or [])
    for rid in linked("finding-requirement", finding.pk):
        if str(rid) in sent:
            continue
        st = RequirementStatus.objects.filter(requirement_id=rid).exclude(state=suggested).first()
        sent.add(str(rid))
        if st is None:
            continue
        code = spec.code(finding.incremental_id)
        for u in st.responsible_users.all():
            notify(
                u,
                "requirement_proposal",
                title={
                    "it": f"Rilievo {code} ({finding.finding_type}) su {st.name}: valuta di portare lo stato a «{suggested}»",
                    "en": f"Finding {code} ({finding.finding_type}) on {st.name}: consider setting the status to “{suggested}”",
                },
                link=f"/compliance/requirements?open={rid}",
            )
    Finding.objects.filter(pk=finding.pk).update(proposal_sent_for=sorted(sent))


# --- checklist ----------------------------------------------------------------------------------------------------------------------
def _add_item(audit: Audit, key: str, source: str, question: str, req=None, pos=0) -> bool:
    if AuditChecklistItem.objects.filter(audit=audit, item_key=key).exists():
        return False
    entity_services.create(
        get_spec("audit_checklist_item"),
        None,
        name="",
        fields={"audit": str(audit.pk), "question": question},
        internal_fields={
            "item_key": key,
            "source": source,
            "position": pos,
            **({"requirement": str(req.pk)} if req else {}),
        },
    )
    return True


def generate_checklist(
    audit: Audit,
    *,
    source: str,
    framework=None,
    function: str = "",
    category: str = "",
    template: str = "",
) -> dict:
    """Crea le voci mancanti (idempotente). ``source``: «requirements» (per framework/funzione/categoria, o i requisiti in ambito) o «template» (uso «audit»)."""
    if audit.status not in ("planned", "in_progress"):
        raise ApiError("checklist_locked", 409)
    created = skipped = 0
    base = AuditChecklistItem.objects.filter(audit=audit).count()
    if source == "requirements":
        from apps.compliance.models import Requirement

        qs = Requirement.objects.filter(status_obsolete=False)
        if framework:
            qs = qs.filter(framework_id=framework)
            if function:
                qs = qs.filter(function=function)
            if category:
                qs = qs.filter(category=category)
        else:
            ids = linked("audit-requirement", audit.pk)
            if not ids:
                raise ApiError("checklist_no_scope", 400)
            qs = qs.filter(pk__in=ids)
        for n, r in enumerate(qs.order_by("framework__name", "name"), start=base + 1):
            if _add_item(
                audit, f"req:{r.pk}", "requirement", f"{r.name} — {r.description}".strip(" —"), r, n
            ):
                created += 1
            else:
                skipped += 1
    elif source == "template":
        from apps.questionnaires import engine
        from apps.questionnaires.models import QuestionnaireTemplate, TemplateVersion

        t = QuestionnaireTemplate.objects.filter(code=template, usage="audit").first()
        v = (
            TemplateVersion.objects.filter(template=t, status="published")
            .order_by("-number")
            .first()
            if t
            else None
        )
        if v is None:
            raise ApiError("template_not_published", 409, template=template)
        for n, (_, q) in enumerate(engine.questions(v.structure), start=base + 1):
            text = (q.get("text") or {}).get("it") or q["code"]
            if _add_item(audit, f"tpl:{t.code}:{q['code']}", "template", text, None, n):
                created += 1
            else:
                skipped += 1
    else:
        raise ApiError("invalid_request", 400)
    return {"created": created, "skipped": skipped}


def checklist_summary(audit: Audit) -> dict:
    from collections import Counter as C

    return dict(C(AuditChecklistItem.objects.filter(audit=audit).values_list("result", flat=True)))
