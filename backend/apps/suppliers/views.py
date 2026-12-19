from __future__ import annotations

from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.entities import scoping
from apps.entities import services as entity_services
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec
from apps.portal import services as portal
from apps.portal.models import PortalAccess, PortalAccessLog, PortalSettings

from . import services
from .models import OPEN_STATES, AssessmentInstance

SUPPLY_RISKS = (
    "R24",
    "R27",
    "R28",
    "R29",
    "R30",
    "R41",
)  # rischi del catalogo pertinenti alle terze parti (§9.5)


def _need(user, resource, action):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


def _get(key, pk, user, action="view"):
    spec = get_spec(key)
    obj = scoping.restrict(spec.model.objects.filter(pk=pk), spec, user, action).first()
    if obj is None:
        raise ApiError("not_found", 404)
    return obj


def _links(def_name: str, side: str, ids) -> dict:
    d = ConnectionDefinition.objects.filter(name=def_name).first()
    out: dict = {i: [] for i in ids}
    if d is None:
        return out
    other = "to_id" if side == "from" else "from_id"
    for c in Connection.objects.filter(definition=d, **{f"{side}_id__in": list(ids)}):
        out[getattr(c, f"{side}_id")].append(getattr(c, other))
    return out


def _names(key: str, ids) -> dict:
    spec = get_spec(key)
    return {o.pk: o.name for o in spec.model.objects.filter(pk__in=set(ids))} if spec else {}


def _level_rank(catalog: str) -> dict:
    from apps.catalogs import queries

    return queries.rank(catalog)


def _instance_row(i: AssessmentInstance, today: date) -> dict:
    return {
        "id": str(i.pk),
        "code": get_spec("assessment_instance").code(i.incremental_id),
        "name": i.name,
        "assessment_type": i.assessment_type,
        "status": i.status,
        "planned_date": i.planned_date,
        "sent_at": i.sent_at,
        "due_date": i.due_date,
        "closed_at": i.closed_at,
        "outcome": i.outcome,
        "recipient_kind": i.recipient_kind,
        "overdue": bool(
            i.due_date and i.due_date < today and i.status in OPEN_STATES and i.status != "planned"
        ),
        "response": str(i.response_id) if i.response_id else None,
    }


class SupplyListView(APIView):
    """Elenco forniture con classificazione, rischio, stato degli assessment e scadenze (§9.5)."""

    def get(self, request):
        _need(request.user, "contract", "view")
        spec = get_spec("contract")
        qs = scoping.restrict(spec.model.objects.all(), spec, request.user, "view")
        p = request.query_params
        if q := p.get("q"):
            qs = qs.filter(Q(name__icontains=q) | Q(subject__icontains=q))
        for f in ("supply_status", "supply_classification", "supply_risk_level"):
            if p.get(f):
                qs = qs.filter(**{f: p[f]})
        if p.get("referent") == "me":
            qs = qs.filter(technical_referent=request.user)
        qs = qs.order_by("name")[:500]
        contracts = list(qs)
        ids = [c.pk for c in contracts]
        orgs = _links("contract-organization", "from", ids)
        org_names = _names("organization", [o for v in orgs.values() for o in v])
        today = timezone.localdate()
        inst_by: dict = {i: [] for i in ids}
        for i in AssessmentInstance.objects.filter(contract_id__in=ids):
            inst_by[i.contract_id].append(i)
        users = {
            u.pk: u.full_name or u.email
            for u in _users({c.technical_referent_id for c in contracts})
        }
        rows = []
        for c in contracts:
            items = inst_by[c.pk]
            open_ = [i for i in items if i.status in OPEN_STATES]
            dues = sorted(i.due_date for i in open_ if i.due_date and i.status != "planned")
            rows.append(
                {
                    "id": str(c.pk),
                    "code": spec.code(c.incremental_id),
                    "name": c.name,
                    "subject": c.subject,
                    "suppliers": [org_names.get(o, "") for o in orgs[c.pk]],
                    "supply_status": c.supply_status,
                    "classification": c.supply_classification,
                    "risk_level": c.supply_risk_level,
                    "referent": users.get(c.technical_referent_id, ""),
                    "end_date": services.contract_date(c, "end_date"),
                    "next_review_date": c.next_review_date,
                    "open_assessments": len(open_),
                    "overdue_assessments": sum(
                        1
                        for i in open_
                        if i.due_date and i.due_date < today and i.status != "planned"
                    ),
                    "next_due": dues[0] if dues else None,
                    "missing_referent": c.technical_referent_id is None,
                }
            )
        return Response({"results": rows, "count": len(rows)})


def _users(ids):
    from apps.accounts.models import User

    return User.objects.filter(pk__in={i for i in ids if i})


class ContractOverviewView(APIView):
    """Scheda fornitura: timeline degli assessment, azioni, sistemi coinvolti, rischi pertinenti del catalogo."""

    def get(self, request, pk):
        c = _get("contract", pk, request.user)
        today = timezone.localdate()
        spec_i = get_spec("assessment_instance")
        insts = (
            scoping.restrict(
                AssessmentInstance.objects.filter(contract=c), spec_i, request.user, "view"
            )
            if request.user.can("assessment_instance", "view")
            else []
        )
        insts = list(insts)
        resp = {r.pk: r for r in _responses(i.response_id for i in insts if i.response_id)}
        timeline = []
        for i in sorted(
            insts, key=lambda x: (x.planned_date or today, x.incremental_id), reverse=True
        ):
            row = _instance_row(i, today)
            r = resp.get(i.response_id)
            row["score"] = r.score if r else None
            row["max_score"] = r.max_score if r else None
            timeline.append(row)
        sys_ids = _links("contract-system", "from", [c.pk])[c.pk]
        systems = [{"id": str(k), "name": v} for k, v in _names("system", sys_ids).items()]
        risks = []
        rspec = get_spec("risk_scenario")
        if rspec is not None and request.user.can("risk_scenario", "view"):
            risks = [
                {"id": str(s.pk), "code": s.code, "name": s.name}
                for s in rspec.model.objects.filter(code__in=SUPPLY_RISKS).order_by("code")
            ]
        asp = get_spec("action")
        actions = []
        if asp is not None and request.user.can("action", "view"):
            ids = [str(i.pk) for i in insts]
            qs = scoping.restrict(
                asp.model.objects.filter(origin_type="assessment_instance", origin_id__in=ids),
                asp,
                request.user,
                "view",
            )
            actions = [
                {
                    "id": str(a.pk),
                    "code": asp.code(a.incremental_id),
                    "name": a.name,
                    "status": a.status,
                    "due_date": a.due_date,
                }
                for a in qs[:50]
            ]
        return Response(
            {"timeline": timeline, "systems": systems, "risks": risks, "actions": actions}
        )


def _responses(ids):
    from apps.questionnaires.models import QuestionnaireResponse

    return QuestionnaireResponse.objects.filter(pk__in=list(ids))


class SupplierSummaryView(APIView):
    """Scheda del fornitore (Organizzazione): riepilogo delle sue forniture."""

    def get(self, request, pk):
        _get("organization", pk, request.user)
        d = ConnectionDefinition.objects.filter(name="contract-organization").first()
        cids = (
            list(
                Connection.objects.filter(definition=d, to_id=pk).values_list("from_id", flat=True)
            )
            if d
            else []
        )
        cspec = get_spec("contract")
        qs = scoping.restrict(cspec.model.objects.filter(pk__in=cids), cspec, request.user, "view")
        contracts = list(qs)
        rank = _level_rank("supply_classification")
        today = timezone.localdate()
        highest = None
        for c in contracts:
            if c.supply_classification and (
                highest is None or rank.get(c.supply_classification, 99) < rank.get(highest, 99)
            ):
                highest = c.supply_classification
        opens = AssessmentInstance.objects.filter(contract__in=contracts, status__in=OPEN_STATES)
        ends = sorted(
            e
            for c in contracts
            if (e := services.contract_date(c, "end_date"))
            and e >= today
            and c.supply_status != "cessata"
        )
        reviews = sorted(c.next_review_date for c in contracts if c.next_review_date)
        return Response(
            {
                "contracts": [
                    {
                        "id": str(c.pk),
                        "code": cspec.code(c.incremental_id),
                        "name": c.name,
                        "supply_status": c.supply_status,
                        "classification": c.supply_classification,
                        "risk_level": c.supply_risk_level,
                        "end_date": services.contract_date(c, "end_date"),
                    }
                    for c in contracts
                ],
                "highest_classification": highest,
                "open_assessments": opens.count(),
                "next_contract_end": ends[0] if ends else None,
                "next_review": reviews[0] if reviews else None,
            }
        )


class CalendarView(APIView):
    """Assessment programmati e in scadenza in un intervallo di date (default: 3 mesi da oggi)."""

    def get(self, request):
        _need(request.user, "assessment_instance", "view")
        spec = get_spec("assessment_instance")
        today = timezone.localdate()
        try:
            start = (
                date.fromisoformat(request.query_params.get("from", ""))
                if request.query_params.get("from")
                else today - timedelta(days=15)
            )
            end = (
                date.fromisoformat(request.query_params.get("to", ""))
                if request.query_params.get("to")
                else today + timedelta(days=90)
            )
        except ValueError as exc:
            raise ApiError("invalid_filter", 400, field="from") from exc
        qs = scoping.restrict(
            AssessmentInstance.objects.exclude(status="cancelled"), spec, request.user, "view"
        )
        events = []
        for i in qs.filter(
            Q(planned_date__range=(start, end)) | Q(due_date__range=(start, end))
        ).select_related("contract")[:500]:
            row = _instance_row(i, today)
            if i.planned_date and start <= i.planned_date <= end and i.status == "planned":
                events.append({**row, "date": i.planned_date, "kind": "planned"})
            if i.due_date and start <= i.due_date <= end and i.status != "planned":
                events.append({**row, "date": i.due_date, "kind": "due"})
        events.sort(key=lambda e: (e["date"], e["name"]))
        return Response({"from": start, "to": end, "events": events})


class PortalInfoView(APIView):
    """Accessi e registro degli accessi del portale per un'istanza (solo fornitore)."""

    def get(self, request, pk):
        i = _get("assessment_instance", pk, request.user)
        accesses = [
            {
                "id": str(a.pk),
                "email": a.contact_email,
                "created_at": a.created_at,
                "expires_at": a.expires_at,
                "revoked_at": a.revoked_at,
                "state": portal.access_state(a),
            }
            for a in PortalAccess.objects.filter(instance=i)[:20]
        ]
        logs = [
            {
                "at": lg.at,
                "ip": lg.ip,
                "user_agent": lg.user_agent,
                "event": lg.event,
                "detail": lg.detail,
            }
            for lg in PortalAccessLog.objects.filter(access__instance=i)[:200]
        ]
        return Response({"accesses": accesses, "logs": logs})


class PortalResendView(APIView):
    """Rimanda il link (nuovo token: quelli precedenti decadono)."""

    def post(self, request, pk):
        i = _get("assessment_instance", pk, request.user, "edit")
        _need(request.user, "assessment_instance", "edit")
        if i.recipient_kind != "supplier" or i.status not in ("sent", "in_progress", "rejected"):
            raise ApiError("transition_not_allowed", 409)
        portal.issue_access(i, kind="reminder")
        return Response({"ok": True})


class ClaimView(APIView):
    """Con destinatario «ruolo»: chi apre per primo si assegna la compilazione."""

    def post(self, request, pk):
        i = _get("assessment_instance", pk, request.user)
        if i.recipient_user_id or not i.recipient_role or request.user.role != i.recipient_role:
            raise ApiError("claim_not_allowed", 409)
        entity_services.set_computed(
            get_spec("assessment_instance"),
            i,
            {"recipient_user": str(request.user.pk)},
            note="claim",
        )
        if i.response_id:
            entity_services.set_computed(
                get_spec("questionnaire_response"),
                i.response,
                {"respondent": str(request.user.pk)},
                note="claim",
            )
        return Response({"response": str(i.response_id) if i.response_id else None})


class ActionsView(APIView):
    """Azioni nate dall'assessment (es. dall'analisi dei rischi)."""

    def post(self, request, pk):
        i = _get("assessment_instance", pk, request.user)
        _need(request.user, "action", "create")
        from apps.tasks.actions import create_from_origin

        title = str(request.data.get("title") or "").strip()
        if not title:
            raise ApiError("invalid_field", 400, field="title", reason="required")
        a = create_from_origin(
            request.user,
            origin_type="assessment_instance",
            origin_id=i.pk,
            title=title[:300],
            action_type="azione_fornitore",
            description=str(request.data.get("description") or ""),
            assignee=request.data.get("assignee")
            or (
                str(i.contract.technical_referent_id) if i.contract.technical_referent_id else None
            ),
            due_date=request.data.get("due_date") or None,
        )
        return Response({"id": str(a.pk)}, status=201)


class PortalSettingsView(APIView):
    def _admin(self, request):
        if not request.user.is_admin:
            raise ApiError("permission_denied", 403)

    def _out(self, s):
        return {
            "public_url": s.public_url,
            "link_extra_days": s.link_extra_days,
            "otp_minutes": s.otp_minutes,
            "session_minutes": s.session_minutes,
            "intro_it": s.intro_it,
            "intro_en": s.intro_en,
        }

    def get(self, request):
        self._admin(request)
        return Response(self._out(PortalSettings.load()))

    def put(self, request):
        self._admin(request)
        s, d = PortalSettings.load(), request.data

        def num(name, lo, hi):
            v = d.get(name, getattr(s, name))
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise ApiError("invalid_field", 400, field=name)
            return v

        url = str(d.get("public_url", s.public_url) or "").strip().rstrip("/")
        if url and not (url.startswith("https://") or url.startswith("http://")):
            raise ApiError("invalid_field", 400, field="public_url")
        s.public_url = url
        s.link_extra_days, s.otp_minutes, s.session_minutes = (
            num("link_extra_days", 0, 90),
            num("otp_minutes", 1, 60),
            num("session_minutes", 5, 480),
        )
        s.intro_it, s.intro_en = (
            str(d.get("intro_it", s.intro_it))[:5000],
            str(d.get("intro_en", s.intro_en))[:5000],
        )
        s.save()
        return Response(self._out(s))
