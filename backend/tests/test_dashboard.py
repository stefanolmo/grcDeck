from datetime import timedelta

import pytest
from django.utils import timezone

from apps.compliance.models import Requirement
from apps.tasks.models import Action
from tests.conftest import make_user
from tests.supply_helpers import client, mk_contract, publish_templates, referent
from tests.test_compliance import fw, req, status
from tests.test_policies import docx_bytes, make_published, mk_doc, setup_distribution, with_targets
from tests.test_risk import (
    R,
    assess,
    complete_item,
    evaluate,
    mk_campaign,
    mk_scenario,
    mk_system,
    plan_items,
    setup_plan,
    start,
)

pytestmark = pytest.mark.django_db
D = "/api/dashboard/"


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


def today():
    return timezone.localdate()


def dash(c, **q):
    r = c.get(D, q)
    assert r.status_code == 200, r.data
    return r.data


def groups(data):
    return {g["key"]: g for g in (data["deadlines"] or {"groups": []})["groups"]}


def mk_action(adm, name, due=None, assignee=None, **fields):
    body = {
        "name": name,
        "fields": {
            "action_type": "generica",
            **({"due_date": due.isoformat()} if due else {}),
            **({"assignee": str(assignee.pk)} if assignee else {}),
            **fields,
        },
    }
    r = adm.post("/api/tasks/actions/", body, format="json")
    assert r.status_code == 201, r.data
    return r.data


def test_request_validation_and_authentication():
    from rest_framework.test import APIClient

    assert APIClient().get(D).status_code in (401, 403)
    assert (
        client(make_user("v@example.com")).get(D, {"widgets": "boh"}).data["code"]
        == "invalid_filter"
    )
    assert (
        client(make_user("v2@example.com")).get(D, {"unit": "non-un-uuid"}).data["code"]
        == "invalid_filter"
    )


def test_widgets_follow_permissions_and_scope(adm):
    board = client(
        make_user("board@example.com", "board")
    )  # sola lettura di policy e piano di trattamento
    data = dash(board)
    assert (
        data["risks"] is None and data["compliance"] is None and data["counters"] is None
    )  # non vede campagne, requisiti, azioni, incidenti
    assert set(groups(data)) == {
        "documents_review_overdue",
        "documents_review_soon",
        "acknowledgements_missing",
    }  # delle scadenze solo documenti (e diffusione: il ruolo vede le versioni)
    only = dash(adm, widgets="counters")
    assert set(only) == {"filters", "counters"} and {
        i["key"] for i in only["counters"]["items"]
    } == {
        "incidents_open",
        "assessments_open",
        "findings_open",
        "breaches_open",
        "requests_open",
        "bia_records_open",
        "plans_to_test",
        "my_actions",
    }


def test_action_deadlines_windows_status_and_links(adm, admin_user):
    t = today()
    over = mk_action(adm, "scaduta", t - timedelta(days=3))
    soon = mk_action(adm, "in scadenza", t + timedelta(days=10))
    edge = mk_action(adm, "al limite", t + timedelta(days=30))
    mk_action(adm, "lontana", t + timedelta(days=31))
    mk_action(adm, "senza data")
    done = mk_action(adm, "verificata", t - timedelta(days=9))
    Action.objects.filter(pk=done["id"]).update(status="verified")
    Action.objects.filter(pk=edge["id"]).update(status="cancelled")
    g = groups(dash(adm))
    assert (
        g["actions_overdue"]["count"] == 1 and g["actions_overdue"]["items"][0]["id"] == over["id"]
    )
    assert g["actions_soon"]["count"] == 1 and g["actions_soon"]["items"][0]["id"] == soon["id"]
    assert (
        f"f.due_date__lte={(t - timedelta(days=1)).isoformat()}" in g["actions_overdue"]["link"]
        and "f.status__in=open,in_progress,suspended" in g["actions_overdue"]["link"]
    )
    # il link porta davvero all'elenco filtrato: stesso risultato dell'API
    q = g["actions_overdue"]["link"].split("?", 1)[1].replace("view=list&", "")
    params = dict(p.split("=", 1) for p in q.split("&"))
    assert [a["id"] for a in adm.get("/api/tasks/actions/", params).data["results"]] == [over["id"]]


def test_mine_filter_and_counters(adm, admin_user):
    other = make_user("other@example.com", "ciso")
    t = today()
    mine = mk_action(adm, "mia", t - timedelta(days=1), assignee=admin_user)
    mk_action(adm, "di altri", t - timedelta(days=1), assignee=other)
    assert groups(dash(adm))["actions_overdue"]["count"] == 2
    d = dash(adm, mine="1")
    assert (
        groups(d)["actions_overdue"]["count"] == 1
        and groups(d)["actions_overdue"]["items"][0]["id"] == mine["id"]
    )
    assert "assigned_to=me" in groups(d)["actions_overdue"]["link"]
    assert {i["key"]: i["count"] for i in d["counters"]["items"]}[
        "my_actions"
    ] == 1  # l'indicatore «mie» non dipende dal filtro


def test_unit_filter_includes_subunits_and_reports_where_it_does_not_apply(adm):
    root = adm.post(
        "/api/inventory/organizations/",
        {"name": "Direzione", "custom_fields": {"kind": "department"}},
        format="json",
    ).data
    sub = adm.post(
        "/api/inventory/organizations/",
        {
            "name": "Reparto IT",
            "custom_fields": {"kind": "department"},
            "connections": {"organization-children__rev": [root["id"]]},
        },
        format="json",
    ).data
    elsewhere = adm.post(
        "/api/inventory/organizations/",
        {"name": "Altrove", "custom_fields": {"kind": "department"}},
        format="json",
    ).data
    t = today()
    for name, unit in (
        ("in direzione", root),
        ("nel reparto", sub),
        ("altrove", elsewhere),
        ("senza unità", None),
    ):
        a = mk_action(adm, name, t - timedelta(days=2))
        if unit:
            adm.patch(
                f"/api/tasks/actions/{a['id']}/",
                {"connections": {"action-organization": [unit["id"]]}},
                format="json",
            )
    d = dash(adm, unit=root["id"])
    g = groups(d)["actions_overdue"]
    assert (
        g["count"] == 2
        and g["unit_applied"] is True
        and {i["label"].split(" ", 1)[1] for i in g["items"]} == {"in direzione", "nel reparto"}
    )
    assert f"unit_id={root['id']}" in g["link"]
    listing = adm.get(
        "/api/tasks/actions/", {"unit_id": root["id"], "f.status__in": "open,in_progress,suspended"}
    ).data
    assert listing["count"] == 2  # il link dei widget produce lo stesso elenco
    assert groups(d).get("contracts_ending", {}).get("unit_ignored") is True
    assert adm.get("/api/tasks/actions/", {"unit_id": "boh"}).status_code == 400
    assert (
        adm.get("/api/risk/scenarios/", {"unit_id": root["id"]}).data["code"] == "invalid_filter"
    )  # entità senza articolazione


def test_documents_contracts_assessments_incidents_and_pinned_order(adm):
    t = today()
    d1 = mk_doc(adm, name="Politica scaduta")
    d2 = mk_doc(adm, "PRO", "Procedura in scadenza")
    d3 = mk_doc(adm, "PRO", "Procedura ritirata")
    from apps.policies.models import Document

    Document.objects.filter(pk=d1["id"]).update(next_review_date=t - timedelta(days=5))
    Document.objects.filter(pk=d2["id"]).update(next_review_date=t + timedelta(days=12))
    Document.objects.filter(pk=d3["id"]).update(
        next_review_date=t - timedelta(days=5), status="withdrawn"
    )
    publish_templates(adm)
    ref = referent()
    c = mk_contract(
        adm, referent=ref, custom_fields={"end_date": (t + timedelta(days=20)).isoformat()}
    )
    ended = mk_contract(
        adm,
        "Cessata",
        referent=ref,
        supply_status="cessata",
        custom_fields={"end_date": (t + timedelta(days=5)).isoformat()},
    )
    from apps.suppliers.models import AssessmentInstance

    AssessmentInstance.objects.filter(contract_id=c["id"]).update(due_date=t - timedelta(days=4))
    inc = adm.post(
        "/api/incidents/incidents/",
        {
            "name": "Ransomware",
            "fields": {
                "awareness_at": (timezone.now() - timedelta(hours=2)).isoformat(),
                "personal_data_breach": True,
            },
        },
        format="json",
    ).data
    data = dash(adm)
    g = groups(data)
    assert (
        list(g)[0] == "incident_notifications" and g["incident_notifications"]["pinned"] is True
    )  # sempre in cima
    assert (
        g["incident_notifications"]["items"][0]["id"] == inc["id"]
        and g["incident_notifications"]["items"][0]["remaining_seconds"] > 0
    )
    assert [i["id"] for i in g["documents_review_overdue"]["items"]] == [d1["id"]] and g[
        "documents_review_overdue"
    ]["count"] == 1  # ritirato escluso
    assert [i["id"] for i in g["documents_review_soon"]["items"]] == [d2["id"]]
    assert [i["id"] for i in g["contracts_ending"]["items"]] == [c["id"]]  # cessata esclusa
    assert g["assessments_late"]["count"] == 1 and g["assessments_late"]["items"][0][
        "label"
    ].startswith("ASM")
    assert ended
    # senza incidenti con passi da inviare il gruppo non compare
    from apps.incidents.models import IncidentNotification

    IncidentNotification.objects.update(status="not_due")
    assert "incident_notifications" not in groups(dash(adm))


def test_referent_sees_only_own_contracts_and_assessments(adm):
    publish_templates(adm)
    r1, r2 = referent("r1@example.com"), referent("r2@example.com")
    t = today()
    for name, r in (("Mia", r1), ("Altrui", r2)):
        c = mk_contract(
            adm, name, referent=r, custom_fields={"end_date": (t + timedelta(days=10)).isoformat()}
        )
        from apps.suppliers.models import AssessmentInstance

        AssessmentInstance.objects.filter(contract_id=c["id"]).update(
            due_date=t - timedelta(days=1)
        )
    g = groups(dash(client(r1)))
    assert [i["label"].split(" ", 1)[1] for i in g["contracts_ending"]["items"]] == ["Mia"] and g[
        "assessments_late"
    ]["count"] == 1
    assert groups(dash(adm))["assessments_late"]["count"] == 2


def test_acknowledgements_missing_counts_current_versions_only(adm):
    root, sub, other, users = setup_distribution(adm)
    d = mk_doc(adm)
    with_targets(adm, d, root)
    make_published(adm, d, "1.0", docx_bytes("uno"))
    g = groups(dash(adm))["acknowledgements_missing"]
    assert (
        g["count"] == 3 and g["documents"] == 1 and g["items"][0]["count"] == 3
    )  # Anna, Bruno, Elena
    from apps.policies.models import Acknowledgement

    a = Acknowledgement.objects.filter(user=users["anna"]).first()
    Acknowledgement.objects.filter(pk=a.pk).update(acknowledged_at=timezone.now())
    assert groups(dash(adm))["acknowledgements_missing"]["count"] == 2
    make_published(adm, d, "1.1", docx_bytes("due"), name="b.docx", date="2027-09-01")
    assert (
        groups(dash(adm))["acknowledgements_missing"]["count"] == 3
    )  # contano solo quelle della versione in vigore


def test_risks_widget_heatmaps_bands_top_and_plan_progress(adm):
    c, plan = setup_plan(adm, n_high=2)
    r = dash(adm, widgets="risks")["risks"]
    assert r["campaign"]["id"] == c["id"] and [x["id"] for x in r["campaigns"]] == [c["id"]]
    assert (
        sum(x["count"] for x in r["inherent"]) == 3
        and sum(x["count"] for x in r["current"]) == 3
        and sum(x["count"] for x in r["expected"]) == 0
    )
    bands = {b["code"]: b["count"] for b in r["bands"]}
    assert (
        bands["ALTO"] == 2
        and sum(bands.values()) == 3
        and [b["code"] for b in r["bands"]] == [b["code"] for b in r["scales"]["bands"]]
    )
    assert (
        [t["scenario"] for t in r["top"]][:2] in (["P0", "P1"], ["P1", "P0"])
        and r["top"][0]["score"] == 100
        and r["top"][-1]["scenario"] == "LOW"
    )
    assert (
        r["by_group"][0]["total"] == 3
        and r["progress"]["items"] == 2
        and r["progress"]["measures"] == 0
    )
    assert r["link"] == f"/risk/campaigns/{c['id']}"
    # misure: due azioni collegate alle righe, una completata e una verificata
    items = plan_items(adm, plan["id"])
    a1, a2 = mk_action(adm, "misura 1"), mk_action(adm, "misura 2")
    complete_item(adm, items[0])
    adm.patch(
        f"{R}plan-items/{items[0]['id']}/",
        {"connections": {"treatment-item-action": [a1["id"], a2["id"]]}},
        format="json",
    )
    Action.objects.filter(pk=a1["id"]).update(status="completed")
    Action.objects.filter(pk=a2["id"]).update(status="verified")
    from django.core.cache import cache

    cache.clear()
    p = dash(adm, widgets="risks")["risks"]["progress"]
    assert (p["items"], p["items_with_measures"], p["measures"], p["completed"], p["verified"]) == (
        2,
        1,
        2,
        2,
        1,
    )
    cache.clear()
    assert (
        dash(adm, widgets="risks", mine="1")["risks"]["progress"]["measures"] == 0
    )  # nessuna misura assegnata a me
    assert dash(adm, widgets="risks", mine="1")["risks"]["mine_note"] is True


def test_risks_campaign_selection_and_visibility(adm):
    mk_system(adm, "S", ["privilegi"], bia="ALTO")
    mk_scenario(adm, "X1")
    c1 = mk_campaign(adm, 2026)
    c2 = mk_campaign(adm, 2027)
    start(adm, c2["id"])
    adm.post(f"{R}campaigns/{c2['id']}/generate-assessments/", {}, format="json")
    evaluate(adm, assess(adm, c2["id"], "X1"), "PROBABILE", "ALTO")
    d = dash(adm, widgets="risks")["risks"]
    assert d["campaign"]["id"] == c2["id"]  # quella in corso
    sel = dash(adm, widgets="risks", campaign=c1["id"])["risks"]
    assert (
        sel["campaign"]["id"] == c1["id"]
        and sel["current"] == []
        and {x["id"] for x in sel["campaigns"]} == {c1["id"], c2["id"]}
    )
    assert (
        dash(adm, widgets="risks", campaign="non-esiste")["risks"]["campaign"]["id"] == c2["id"]
    )  # id sconosciuto: si ricade sul predefinito
    owner = client(make_user("owner@example.com", "owner"))
    assert (
        dash(owner, widgets="risks")["risks"]["campaign"]["id"] == c2["id"]
    )  # sola lettura generale
    assert dash(client(make_user("board@example.com", "board")), widgets="risks")["risks"] is None


def test_risks_widget_empty_without_campaigns(adm):
    assert dash(adm, widgets="risks")["risks"] == {"campaigns": [], "campaign": None}


def test_compliance_widget_percentages_not_implemented_ict_and_exceptions(adm):
    f = fw(adm, "NIS", active=True)
    ra = req(adm, f["id"], "GV.OC-01.1")
    rb = req(adm, f["id"], "GV.OC-01.2")
    rc = req(adm, f["id"], "PR.AA-03.1")
    rd = req(adm, f["id"], "PR.AA-03.2")
    status(adm, ra["id"], "attuato")
    status(adm, rb["id"], "non_attuato")
    status(adm, rc["id"], "parzialmente_attuato")  # rd non valutato
    c = dash(adm, widgets="compliance")["compliance"]
    nis = next(x for x in c["frameworks"] if x["name"] == "NIS")
    assert (
        nis["summary"]["total"] == 4
        and nis["summary"]["percentage"] == 50.0
        and nis["summary"]["not_assessed"] == 1
    )
    fn = {x["code"]: x for x in nis["functions"]}
    assert (
        fn["GV"]["percentage"] == 50.0
        and fn["PR"]["percentage"] == 50.0
        and fn["PR"]["not_assessed"] == 1
    )
    assert (
        c["not_implemented_total"] == 1
        and c["not_implemented"][0]
        == {"framework": "NIS", "function": "GV", "category": "GV.OC", "count": 1}
        or c["not_implemented"][0]["count"] == 1
    )
    assert nis["link"] == f"/compliance/requirements?view=tree&framework={f['id']}" and c["ict"][
        "link"
    ].endswith("view=ict")
    assert rd


def test_compliance_ict_scope_exceptions_and_filters(adm):
    f = fw(adm, "PSNC", active=True)
    r1 = req(
        adm, f["id"], "PR.AA-03.1", scope="qualified_systems", scope_qualifications=["BENE_ICT"]
    )
    r2 = req(adm, f["id"], "PR.AA-03.2")
    s = status(adm, r1["id"], "non_attuato")
    status(adm, r2["id"], "attuato")
    sysd = mk_system(adm, "ERP", quals=["BENE_ICT"])
    mk_system(adm, "Intranet")
    adm.put(
        f"/api/compliance/requirement-statuses/{s['id']}/exceptions/",
        {
            "exceptions": [
                {"target_type": "system", "target": sysd["id"], "state": "attuato", "note": "ok"}
            ]
        },
        format="json",
    )
    c = dash(adm, widgets="compliance")["compliance"]
    assert (
        c["ict"]["requirements"] == 1
        and c["ict"]["systems"] == 1
        and c["ict"]["summary"]["percentage"] == 0.0
    )
    assert c["exceptions_open"] == 1
    assert dash(adm, widgets="compliance", mine="1")["compliance"]["mine_ignored"] is True
    assert Requirement.objects.count() == 2


def test_heavy_widgets_are_cached_per_user_and_filter_but_deadlines_are_live(adm):
    t = today()
    mk_action(adm, "una", t - timedelta(days=1))
    assert groups(dash(adm, widgets="deadlines"))["actions_overdue"]["count"] == 1
    mk_action(adm, "due", t - timedelta(days=1))
    assert (
        groups(dash(adm, widgets="deadlines"))["actions_overdue"]["count"] == 2
    )  # le scadenze non sono in cache
    f = fw(adm, "NIS", active=True)
    r = req(adm, f["id"], "GV.OC-01.1")
    assert (
        dash(adm, widgets="compliance")["compliance"]["frameworks"][0]["summary"]["assessed"] == 0
    )
    status(adm, r["id"], "attuato")
    assert (
        dash(adm, widgets="compliance")["compliance"]["frameworks"][0]["summary"]["assessed"] == 0
    )  # ancora la copia in cache
    assert (
        client(make_user("an@example.com", "risk_analyst"))
        .get(D, {"widgets": "compliance"})
        .data["compliance"]["frameworks"][0]["summary"]["assessed"]
        == 1
    )  # altro utente: calcolo nuovo


def test_findings_in_counters_and_deadlines(adm):
    a = adm.post(
        "/api/audit/audits/", {"name": "A", "fields": {"audit_type": "internal"}}, format="json"
    ).data
    t = today()
    for name, due in (
        ("scaduto", t - timedelta(days=2)),
        ("prossimo", t + timedelta(days=9)),
        ("lontano", t + timedelta(days=60)),
    ):
        adm.post(
            "/api/audit/findings/",
            {
                "name": name,
                "fields": {"audit": a["id"], "finding_type": "minor", "due_date": due.isoformat()},
            },
            format="json",
        )
    d = dash(adm)
    g = groups(d)
    assert (
        g["findings_overdue"]["count"] == 1
        and g["findings_soon"]["count"] == 1
        and "f.status__in=open,in_remediation" in g["findings_overdue"]["link"]
    )
    assert {i["key"]: i["count"] for i in d["counters"]["items"]}["findings_open"] == 3
    q = g["findings_overdue"]["link"].split("?", 1)[1]
    params = dict(p.split("=", 1) for p in q.split("&"))
    assert [f["name"] for f in adm.get("/api/audit/findings/", params).data["results"]] == [
        "scaduto"
    ]
