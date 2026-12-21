import io
from datetime import timedelta

import pytest
from django.utils import timezone
from openpyxl import load_workbook

from apps.audit import services
from apps.audit.models import AuditChecklistItem, Finding
from apps.notifications.models import Notification
from apps.tasks.actions import create_from_origin
from apps.tasks.models import Action
from tests.conftest import make_user
from tests.supply_helpers import Q, T, choice, client, struct
from tests.test_compliance import fw, req, status

pytestmark = pytest.mark.django_db
A = "/api/audit/"


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


def mk_audit(adm, audit_type="internal", expect=201, **fields):
    r = adm.post(
        A + "audits/",
        {"name": "Audit accessi", "fields": {"audit_type": audit_type, **fields}},
        format="json",
    )
    assert r.status_code == expect, r.data
    return r.data


def tr(c, base, oid, to, note="", expect=200, **kw):
    r = c.post(f"{A}{base}/{oid}/transition/", {"to": to, "note": note, **kw}, format="json")
    assert r.status_code == expect, r.data
    return r


def mk_finding(adm, audit, ftype="major", expect=201, connections=None, **fields):
    body = {
        "name": "Accessi privilegiati senza revisione",
        "description": "dettaglio",
        "fields": {"audit": audit["id"], "finding_type": ftype, **fields},
    }
    if connections:
        body["connections"] = connections
    r = adm.post(A + "findings/", body, format="json")
    assert r.status_code == expect, r.data
    return r.data


def report_file(adm):
    return adm.post(
        "/api/files/", {"file": io.BytesIO(b"%PDF-1.4 rapporto")}, format="multipart"
    ).data["id"]


# --- programma ------------------------------------------------------------------------------------------------------------
def test_program_unique_year_lifecycle_and_rules(adm):
    r = adm.post(
        A + "programs/", {"fields": {"year": 2027, "objectives": "Verificare NIS"}}, format="json"
    )
    assert (
        r.status_code == 201
        and r.data["name"] == "Programma di audit 2027"
        and r.data["fields"]["status"] == "draft"
    )
    pid = r.data["id"]
    assert (
        adm.post(A + "programs/", {"fields": {"year": 2027}}, format="json").status_code == 409
    )  # un solo programma per anno
    ciso = client(make_user("ciso@example.com", "ciso"))
    auditor = client(make_user("aud@example.com", "auditor"))
    assert tr(auditor, "programs", pid, "approved", expect=403)  # l'approvazione è del CISO
    tr(ciso, "programs", pid, "approved")
    a = mk_audit(adm, program=pid)
    assert (
        adm.patch(f"{A}programs/{pid}/", {"fields": {"year": 2028}}, format="json").data["code"]
        == "program_year_locked"
    )
    assert adm.delete(f"{A}programs/{pid}/").data["code"] == "program_not_deletable"
    tr(adm, "programs", pid, "closed")
    assert (
        adm.patch(f"{A}programs/{pid}/", {"fields": {"objectives": "x"}}, format="json").data[
            "code"
        ]
        == "entity_locked"
    )
    assert a["fields"]["program"]["id"] == pid
    empty = adm.post(A + "programs/", {"fields": {"year": 2030}}, format="json").data
    assert adm.delete(f"{A}programs/{empty['id']}/").status_code == 204


# --- audit e codici ------------------------------------------------------------------------------------------------------------
def test_audit_codes_per_year_dates_and_type(adm):
    a1 = mk_audit(adm, planned_start="2027-03-01", planned_end="2027-03-15")
    a2 = mk_audit(adm, "supplier", planned_start="2027-09-01")
    b1 = mk_audit(adm, planned_start="2028-01-10")
    assert [x["fields"]["code"] for x in (a1, a2, b1)] == [
        "AUD-2027-01",
        "AUD-2027-02",
        "AUD-2028-01",
    ]
    prog = adm.post(A + "programs/", {"fields": {"year": 2029}}, format="json").data
    assert (
        mk_audit(adm, program=prog["id"])["fields"]["code"] == "AUD-2029-01"
    )  # anno del programma se mancano le date
    year = timezone.localdate().year
    assert mk_audit(adm)["fields"]["code"] == f"AUD-{year}-01"
    assert (
        mk_audit(adm, planned_start="2027-05-01", planned_end="2027-04-01", expect=400)["code"]
        == "audit_dates_invalid"
    )
    assert (
        adm.post(A + "audits/", {"name": "x", "fields": {}}, format="json").status_code == 400
    )  # il tipo è obbligatorio
    assert mk_audit(adm, no_findings=True, expect=400)["code"] == "no_findings_reason_required"
    assert adm.get(A + "audits/", {"search": "AUD-2027-02"}).data["count"] == 1


def test_audit_lifecycle_guards_and_permissions(adm):
    a = mk_audit(adm, planned_start="2027-03-01")
    aid = a["id"]
    auditor = client(make_user("aud@example.com", "auditor"))
    ciso = client(make_user("ciso@example.com", "ciso"))
    tr(auditor, "audits", aid, "in_progress")
    assert (
        adm.get(f"{A}audits/{aid}/").data["fields"]["start_date"]
        == timezone.localdate().isoformat()
    )
    tr(auditor, "audits", aid, "report")
    assert tr(auditor, "audits", aid, "in_progress", expect=400)["code"] if False else True
    assert (
        tr(auditor, "audits", aid, "in_progress", expect=400).data["code"]
        == "transition_note_required"
    )
    tr(auditor, "audits", aid, "in_progress", "integrazioni")
    tr(auditor, "audits", aid, "report")
    assert tr(auditor, "audits", aid, "closed", expect=403)  # chiudere è un'approvazione
    r = tr(ciso, "audits", aid, "closed", expect=409)
    assert r.data["code"] == "audit_report_required"
    adm.patch(f"{A}audits/{aid}/", {"fields": {"report": [report_file(adm)]}}, format="json")
    assert (
        tr(ciso, "audits", aid, "closed", expect=409).data["code"] == "audit_findings_required"
    )  # nessun rilievo e nessuna dichiarazione
    adm.patch(
        f"{A}audits/{aid}/",
        {"fields": {"no_findings": True, "no_findings_reason": "Nessuna anomalia riscontrata"}},
        format="json",
    )
    mk_finding(adm, {"id": aid})
    assert (
        tr(ciso, "audits", aid, "closed", expect=409).data["code"] == "audit_findings_contradiction"
    )
    adm.patch(f"{A}audits/{aid}/", {"fields": {"no_findings": False}}, format="json")
    tr(ciso, "audits", aid, "closed")
    got = adm.get(f"{A}audits/{aid}/").data["fields"]
    assert got["status"] == "closed" and got["end_date"] == timezone.localdate().isoformat()
    assert (
        adm.patch(f"{A}audits/{aid}/", {"name": "x"}, format="json").data["code"] == "entity_locked"
    )
    assert mk_finding(adm, {"id": aid}, expect=409)["code"] == "audit_closed"
    assert adm.delete(f"{A}audits/{aid}/").data["code"] == "audit_not_deletable"


def test_audit_with_declaration_closes_without_findings(adm):
    a = mk_audit(adm, no_findings=True, no_findings_reason="Ambito verificato senza anomalie")
    aid = a["id"]
    for to in ("in_progress", "report"):
        tr(adm, "audits", aid, to)
    adm.patch(f"{A}audits/{aid}/", {"fields": {"report": [report_file(adm)]}}, format="json")
    tr(adm, "audits", aid, "closed")
    assert mk_audit(adm, "supplier")["fields"]["status"] == "planned"


def test_audit_type_locked_once_it_has_children_and_delete_rules(adm):
    a = mk_audit(adm, "external")
    adm.post(
        A + "requests/", {"name": "Politica accessi", "fields": {"audit": a["id"]}}, format="json"
    )
    assert (
        adm.patch(
            f"{A}audits/{a['id']}/", {"fields": {"audit_type": "internal"}}, format="json"
        ).data["code"]
        == "audit_type_locked"
    )
    fresh = mk_audit(adm)
    assert adm.delete(f"{A}audits/{fresh['id']}/").status_code == 204


# --- checklist --------------------------------------------------------------------------------------------------------------------
def mk_framework(adm):
    f = fw(adm, "NIS", active=True)
    for code in ("GV.OC-01.1", "GV.OC-02.1", "PR.AA-03.1", "PR.AA-03.2"):
        req(adm, f["id"], code)
    return f


def test_checklist_from_requirements_is_idempotent_and_filterable(adm):
    f = mk_framework(adm)
    a = mk_audit(adm)

    def gen(**b):
        return adm.post(
            f"{A}audits/{a['id']}/generate-checklist/",
            {"source": "requirements", **b},
            format="json",
        )

    r = gen(framework=f["id"], function="PR")
    assert r.status_code == 201 and r.data == {"created": 2, "skipped": 0}
    assert gen(framework=f["id"], function="PR").data == {
        "created": 0,
        "skipped": 2,
    }  # nessun doppione
    assert gen(framework=f["id"], category="GV.OC").data == {"created": 2, "skipped": 0}
    assert gen(framework=f["id"]).data == {"created": 0, "skipped": 4}
    items = adm.get(A + "checklist/", {"f.audit": a["id"], "page_size": 50}).data["results"]
    assert (
        len(items) == 4
        and {i["fields"]["result"] for i in items} == {"not_verified"}
        and items[0]["name"].startswith(a["fields"]["code"])
    )
    assert (
        "GV.OC-01.1"
        in AuditChecklistItem.objects.get(
            item_key__startswith="req:", question__contains="GV.OC-01.1"
        ).question
    )
    one = items[0]
    ev = report_file(adm)
    r = adm.patch(
        f"{A}checklist/{one['id']}/",
        {"fields": {"result": "non_compliant", "notes": "manca la revisione", "evidence": [ev]}},
        format="json",
    )
    assert (
        r.status_code == 200
        and r.data["fields"]["result"] == "non_compliant"
        and len(r.data["fields"]["evidence"]) == 1
    )
    assert (
        adm.patch(
            f"{A}checklist/{one['id']}/", {"fields": {"result": "boh"}}, format="json"
        ).status_code
        == 400
    )


def test_checklist_from_scope_links_template_and_lock(adm):
    f = mk_framework(adm)
    a = mk_audit(adm)
    url = f"{A}audits/{a['id']}/generate-checklist/"
    assert (
        adm.post(url, {"source": "requirements"}, format="json").data["code"]
        == "checklist_no_scope"
    )
    rids = [
        r["id"]
        for r in adm.get(
            "/api/compliance/requirements/", {"f.framework": f["id"], "page_size": 10}
        ).data["results"]
    ][:2]
    adm.patch(f"{A}audits/{a['id']}/", {"connections": {"audit-requirement": rids}}, format="json")
    assert (
        adm.post(url, {"source": "requirements"}, format="json").data["created"] == 2
    )  # i requisiti in ambito
    # template di questionario con uso «audit»
    t = adm.post(
        "/api/questionnaires/templates/",
        {"name": "Check accessi", "fields": {"code": "CHK_ACCESSI", "usage": "audit"}},
        format="json",
    ).data
    v = adm.post(
        "/api/questionnaires/versions/",
        {
            "fields": {
                "template": t["id"],
                "structure": struct(
                    [
                        choice(
                            "q1",
                            "Gli accessi sono revisionati?",
                            [("si", 1), ("no", 0)],
                            required=False,
                        ),
                        {"code": "q2", "type": "yes_no", "text": T("Esiste un registro?")},
                    ],
                    [],
                ),
            }
        },
        format="json",
    ).data
    assert (
        adm.post(url, {"source": "template", "template": "CHK_ACCESSI"}, format="json").data["code"]
        == "template_not_published"
    )
    adm.post(
        f"/api/questionnaires/versions/{v['id']}/transition/", {"to": "published"}, format="json"
    )
    assert adm.post(url, {"source": "template", "template": "CHK_ACCESSI"}, format="json").data == {
        "created": 2,
        "skipped": 0,
    }
    assert adm.post(url, {"source": "template", "template": "CHK_ACCESSI"}, format="json").data == {
        "created": 0,
        "skipped": 2,
    }
    other = adm.post(
        "/api/questionnaires/templates/",
        {"name": "Fornitore", "fields": {"code": "ALTRO", "usage": "generico"}},
        format="json",
    ).data
    assert (
        other
        and adm.post(url, {"source": "template", "template": "ALTRO"}, format="json").status_code
        == 409
    )  # uso diverso da «audit»
    assert adm.post(url, {"source": "boh"}, format="json").status_code == 400
    # la checklist si blocca da «rapporto»
    tr(adm, "audits", a["id"], "in_progress")
    tr(adm, "audits", a["id"], "report")
    assert (
        adm.post(url, {"source": "template", "template": "CHK_ACCESSI"}, format="json").data["code"]
        == "checklist_locked"
    )
    item = adm.get(A + "checklist/", {"f.audit": a["id"]}).data["results"][0]
    assert (
        adm.patch(
            f"{A}checklist/{item['id']}/", {"fields": {"result": "compliant"}}, format="json"
        ).data["code"]
        == "checklist_locked"
    )
    assert Q


# --- rilievi ---------------------------------------------------------------------------------------------------------------------------
def test_finding_code_links_and_requirement_proposal_once(adm):
    f = fw(adm, "NIS", active=True)
    r1, r2 = req(adm, f["id"], "PR.AA-03.1"), req(adm, f["id"], "PR.AA-03.2")
    owner = make_user("resp@example.com", "owner")
    s1 = (
        status(adm, r1["id"], "attuato", responsible_users=None)
        if False
        else status(adm, r1["id"], "attuato")
    )
    adm.patch(
        f"/api/compliance/requirement-statuses/{s1['id']}/",
        {"responsible_users": [str(owner.pk)]},
        format="json",
    )
    s2 = status(adm, r2["id"], "parzialmente_attuato")
    adm.patch(
        f"/api/compliance/requirement-statuses/{s2['id']}/",
        {"responsible_users": [str(owner.pk)]},
        format="json",
    )
    org = adm.post(
        "/api/inventory/organizations/",
        {"name": "Reparto IT", "custom_fields": {"kind": "department"}},
        format="json",
    ).data
    a = mk_audit(adm)
    Notification.objects.all().delete()
    fd = mk_finding(
        adm,
        a,
        "major",
        connections={
            "finding-requirement": [r1["id"], r2["id"]],
            "finding-organization": [org["id"]],
        },
        due_date="2027-06-30",
    )
    assert fd["code"] == "FND-0001" and fd["fields"]["status"] == "open"
    n = Notification.objects.filter(user=owner, kind="requirement_proposal")
    assert n.count() == 2 and any(
        "non_attuato" in x.title["it"] for x in n
    )  # maggiore → «non attuato» proposto, nulla applicato
    assert (
        adm.get(f"/api/compliance/requirement-statuses/{s1['id']}/").data["fields"]["state"]
        == "attuato"
    )
    adm.patch(f"{A}findings/{fd['id']}/", {"description": "altro testo"}, format="json")
    assert (
        Notification.objects.filter(user=owner, kind="requirement_proposal").count() == 2
    )  # non si ripete a ogni modifica
    minor = mk_finding(adm, a, "minor", connections={"finding-requirement": [r1["id"]]})
    assert (
        minor["code"] == "FND-0002"
        and Notification.objects.filter(
            user=owner, kind="requirement_proposal", title__it__icontains="parzialmente_attuato"
        ).count()
        == 1
    )
    obs = mk_finding(adm, a, "observation", connections={"finding-requirement": [r2["id"]]})
    assert (
        obs and Notification.objects.filter(user=owner, kind="requirement_proposal").count() == 3
    )  # le osservazioni non propongono nulla
    rel = adm.get(f"/api/compliance/requirements/{r1['id']}/relations/").data
    assert any(g["key"] == "finding-requirement" and g["count"] == 2 for g in rel)
    other_audit = mk_audit(adm)
    item = AuditChecklistItem.objects.create(
        audit_id=a["id"], incremental_id=900, item_key="x", source="template", name="x"
    )
    assert (
        mk_finding(adm, other_audit, checklist_item=str(item.pk), expect=400)["code"]
        == "finding_item_mismatch"
    )


def test_finding_actions_progress_closing_and_reopening(adm):
    a = mk_audit(adm)
    fd = mk_finding(adm, a, "major", due_date="2027-06-30")
    fid = fd["id"]
    assert (
        tr(adm, "findings", fid, "in_remediation", expect=409).data["code"]
        == "finding_needs_action"
    )
    assert (
        tr(adm, "findings", fid, "closed", "ok", expect=409).data["code"]
        == "finding_needs_remediation"
    )
    r = adm.post(
        f"{A}findings/{fid}/actions/",
        {"title": "Introdurre la revisione trimestrale degli accessi"},
        format="json",
    )
    assert r.status_code == 201
    act = adm.get(f"/api/tasks/actions/{r.data['id']}/").data["fields"]
    assert (
        act["action_type"] == "rimedio_audit"
        and act["origin_type"] == "finding"
        and act["origin_id"] == fid
        and act["due_date"] == "2027-06-30"
    )
    assert adm.get(f"{A}findings/{fid}/").data["fields"]["status"] == "in_remediation"
    ov = adm.get(f"{A}findings/{fid}/overview/").data
    assert (
        ov["progress"] == {"total": 1, "verified": 0}
        and ov["suggested_state"] == "non_attuato"
        and ov["needs_remediation"] is True
    )
    assert tr(adm, "findings", fid, "closed", expect=409).data["code"] == "actions_not_verified"
    Action.objects.filter(pk=r.data["id"]).update(status="verified")
    assert adm.get(f"{A}findings/{fid}/overview/").data["progress"] == {"total": 1, "verified": 1}
    tr(adm, "findings", fid, "closed", "rimedio verificato")
    assert adm.get(f"{A}findings/{fid}/").data["fields"]["closure_note"] == "rimedio verificato"
    assert (
        adm.patch(f"{A}findings/{fid}/", {"name": "x"}, format="json").data["code"]
        == "entity_locked"
    )
    assert (
        adm.post(f"{A}findings/{fid}/actions/", {"title": "altra"}, format="json").data["code"]
        == "entity_locked"
    )
    # una nuova azione (o una riaperta) riporta il rilievo in rimedio da solo
    obj = Finding.objects.get(pk=fid)
    new = create_from_origin(
        None,
        origin_type="finding",
        origin_id=obj.pk,
        title="Seconda azione",
        action_type="rimedio_audit",
    )
    assert Finding.objects.get(pk=fid).status == "in_remediation" and new
    Action.objects.filter(pk=new.pk).update(status="verified")
    tr(adm, "findings", fid, "closed")
    Action.objects.filter(pk=new.pk).update(status="in_progress")
    services.sync_finding(Finding.objects.get(pk=fid))
    assert (
        Finding.objects.get(pk=fid).status == "in_remediation"
        and Finding.objects.get(pk=fid).closure_note == ""
    )
    # le azioni annullate non contano
    Action.objects.filter(pk=new.pk).update(status="cancelled")
    Action.objects.filter(pk=r.data["id"]).update(status="verified")
    tr(adm, "findings", fid, "closed")
    analyst = client(make_user("an@example.com", "risk_analyst"))
    assert tr(
        analyst, "findings", fid, "in_remediation", "riapro", expect=403
    )  # riaprire = approvazione
    tr(adm, "findings", fid, "in_remediation", "nuove evidenze")


def test_observation_can_close_with_note_without_actions_and_delete_rules(adm):
    a = mk_audit(adm)
    obs = mk_finding(adm, a, "observation")
    tr(adm, "findings", obs["id"], "closed", expect=400)
    tr(adm, "findings", obs["id"], "closed", "presa d'atto")
    imp = mk_finding(adm, a, "improvement")
    assert adm.delete(f"{A}findings/{imp['id']}/").status_code == 204
    withact = mk_finding(adm, a, "minor")
    adm.post(f"{A}findings/{withact['id']}/actions/", {"title": "x"}, format="json")
    assert adm.delete(f"{A}findings/{withact['id']}/").data["code"] == "finding_not_deletable"


def test_finding_audit_is_fixed_and_type_locked_when_closed(adm):
    a, b = mk_audit(adm), mk_audit(adm)
    fd = mk_finding(adm, a, "observation")
    assert (
        adm.patch(f"{A}findings/{fd['id']}/", {"fields": {"audit": b["id"]}}, format="json").data[
            "code"
        ]
        == "finding_audit_immutable"
    )


# --- ispezioni esterne ----------------------------------------------------------------------------------------------------------------
def test_inspection_requests_external_only_with_delivery(adm):
    ext = mk_audit(adm, "external")
    internal = mk_audit(adm)

    def body(a):
        return {
            "name": "Politica di sicurezza vigente",
            "fields": {"audit": a["id"], "requested_at": "2027-05-01", "due_date": "2027-05-10"},
        }

    assert (
        adm.post(A + "requests/", body(internal), format="json").data["code"]
        == "requests_external_only"
    )
    r = adm.post(A + "requests/", body(ext), format="json").data
    rid = r["id"]
    assert r["fields"]["status"] == "open"
    assert (
        tr(adm, "requests", rid, "fulfilled", expect=409).data["code"] == "request_needs_delivery"
    )
    doc = report_file(adm)
    adm.patch(f"{A}requests/{rid}/", {"fields": {"delivered": [doc]}}, format="json")
    tr(adm, "requests", rid, "fulfilled")
    got = adm.get(f"{A}requests/{rid}/").data["fields"]
    assert (
        got["status"] == "fulfilled"
        and got["delivered_at"] == timezone.localdate().isoformat()
        and len(got["delivered"]) == 1
    )
    assert tr(adm, "requests", rid, "open", expect=400).data["code"] == "transition_note_required"
    tr(adm, "requests", rid, "open", "documento da sostituire")
    bad = body(ext)
    bad["fields"]["due_date"] = "2027-04-01"
    assert adm.post(A + "requests/", bad, format="json").data["code"] == "audit_dates_invalid"


# --- viste, export e permessi --------------------------------------------------------------------------------------------------------
def test_overview_counts_and_excel_export(adm):
    f = mk_framework(adm)
    a = mk_audit(adm, "external", planned_start="2027-03-01")
    adm.post(
        f"{A}audits/{a['id']}/generate-checklist/",
        {"source": "requirements", "framework": f["id"], "function": "PR"},
        format="json",
    )
    first = adm.get(A + "checklist/", {"f.audit": a["id"]}).data["results"][0]
    adm.patch(f"{A}checklist/{first['id']}/", {"fields": {"result": "compliant"}}, format="json")
    mk_finding(adm, a, "major")
    mk_finding(adm, a, "observation")
    adm.post(
        A + "requests/", {"name": "Registro accessi", "fields": {"audit": a["id"]}}, format="json"
    )
    ov = adm.get(f"{A}audits/{a['id']}/overview/").data
    assert ov["checklist"] == {"compliant": 1, "not_verified": 1} and ov["checklist_total"] == 2
    assert (
        ov["findings"]["total"] == 2
        and ov["findings"]["by_type"] == {"major": 1, "observation": 1}
        and ov["findings"]["by_state"] == {"open": 2}
    )
    assert ov["requests"] == {"total": 1, "open": 1}
    r = adm.get(f"{A}audits/{a['id']}/export/")
    assert r.status_code == 200 and "AUD-2027-01.xlsx" in r["Content-Disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Audit", "Checklist", "Rilievi", "Richieste"]
    assert [row[0] for row in wb["Rilievi"].iter_rows(min_row=2, values_only=True)] == [
        "FND-0001",
        "FND-0002",
    ]
    assert len(list(wb["Checklist"].iter_rows(min_row=2))) == 2
    viewer = client(make_user("v@example.com"))
    assert (
        viewer.get(f"{A}audits/{a['id']}/overview/").status_code == 200
        and viewer.get(f"{A}audits/{a['id']}/export/").status_code == 403
    )


def test_permissions_auditor_writes_others_read_and_owner_reads(adm):
    auditor = client(make_user("aud@example.com", "auditor"))
    owner = client(make_user("own@example.com", "owner"))
    analyst = client(make_user("an@example.com", "risk_analyst"))
    a = auditor.post(
        A + "audits/", {"name": "Audit", "fields": {"audit_type": "internal"}}, format="json"
    )
    assert a.status_code == 201
    aid = a.data["id"]
    assert (
        auditor.post(
            A + "findings/",
            {"name": "F", "fields": {"audit": aid, "finding_type": "minor"}},
            format="json",
        ).status_code
        == 201
    )
    for c in (owner, analyst):
        assert (
            c.get(A + "findings/").status_code == 200
            and c.get(f"{A}audits/{aid}/").status_code == 200
        )
        assert (
            c.post(
                A + "audits/", {"name": "x", "fields": {"audit_type": "internal"}}, format="json"
            ).status_code
            == 403
        )
        assert (
            c.post(
                A + "findings/",
                {"name": "F", "fields": {"audit": aid, "finding_type": "minor"}},
                format="json",
            ).status_code
            == 403
        )
    assert (
        owner.post(
            f"{A}findings/{Finding.objects.first().pk}/actions/", {"title": "x"}, format="json"
        ).status_code
        == 403
    )
    assert timedelta(days=1)
