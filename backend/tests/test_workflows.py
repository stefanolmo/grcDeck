import pytest

from apps.core import statemachine as sm
from apps.entities.models import Revision
from apps.workflows.models import WorkflowOverride
from tests.conftest import make_user
from tests.supply_helpers import client

pytestmark = pytest.mark.django_db
W = "/api/workflows/"
P = "/api/privacy/"
INC = "/api/incidents/incidents/"


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


def key(entity, to, source=None):
    t = next(
        t
        for t in sm.get_base_machine(entity).transitions
        if t.to == to and (source is None or source in t.sources)
    )
    return t.key


def put(adm, entity, k, body, expect=200):
    r = adm.put(f"{W}machines/{entity}/transitions/{k}/", body, format="json")
    assert r.status_code == expect, r.data
    return r


def mk_request(adm, **fields):
    r = adm.post(
        P + "requests/",
        {
            "name": "Richiesta",
            "fields": {"request_type": "access", "received_at": "2027-03-01", **fields},
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data


def test_no_override_means_code_machines_unchanged():
    for m in sm.base_machines():
        eff = sm.get_machine(m.entity)
        assert [
            (t.key, t.permission, t.note_required, t.guard, t.effects, t.allow)
            for t in eff.transitions
        ] == [
            (t.key, t.permission, t.note_required, t.guard, t.effects, t.allow)
            for t in m.transitions
        ]


def test_keys_are_unique_and_optional_list_is_valid():
    for m in sm.base_machines():
        keys = [t.key for t in m.transitions]
        assert len(keys) == len(set(keys))
        assert sm.OPTIONAL_TRANSITIONS.get(m.entity, frozenset()) <= set(keys)


def test_admin_only_and_summary(adm):
    c = client(make_user("ciso@example.com", "ciso"))
    assert c.get(W + "machines/").status_code == 403
    assert (
        c.put(f"{W}machines/dpia/transitions/draft>dpo_review/", {}, format="json").status_code
        == 403
    )
    s = adm.get(W + "machines/").data["results"]
    assert {x["entity"] for x in s} >= {"dpia", "incident", "action"} and all(
        x["customized"] == 0 for x in s
    )
    d = adm.get(W + "machines/dpia/").data
    assert d["initial"] == "draft" and d["issues"] == [] and len(d["transitions"]) == 4
    assert adm.get(W + "machines/boh/").status_code == 404


def test_limits_are_enforced_by_the_server(adm):
    k = "draft>dpo_review"
    # il permesso non scende mai sotto quello del codice
    kc = "dpo_review>concluded"
    assert (
        put(adm, "dpia", kc, {"permission": "transition"}, 400).data["code"]
        == "workflow_below_minimum"
    )
    assert (
        put(adm, "dpia", "dpo_review>draft", {"note_required": False}, 400).data["code"]
        == "workflow_below_minimum"
    )
    # una transizione obbligatoria non si disattiva
    assert put(adm, "dpia", k, {"enabled": False}, 400).data["code"] == "workflow_not_optional"
    # campi e ruoli devono esistere
    assert put(adm, "dpia", k, {"required_fields": ["boh"]}, 400).data["code"] == "invalid_field"
    assert put(adm, "dpia", k, {"approver_roles": ["boh"]}, 400).data["code"] == "invalid_field"
    assert (
        put(adm, "dpia", k, {"approver_field": "dpo_opinion"}, 400).data["code"] == "invalid_field"
    )
    assert put(adm, "dpia", k, {"segregation": "x"}, 400).data["code"] == "invalid_field"
    assert put(adm, "dpia", k, {"effects": [{"type": "boh"}]}, 400).data["code"] == "invalid_field"
    assert put(adm, "dpia", "x>y", {}, 404).status_code == 404
    assert WorkflowOverride.objects.count() == 0


def mk_incident(adm):
    r = adm.post(INC, {"name": "Incidente", "fields": {}}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def test_permission_raise_note_and_reset(adm):
    i = mk_incident(adm)
    k = "new>in_evaluation"
    put(adm, "incident", k, {"permission": "approve", "note_required": True})
    c = client(
        make_user("an@example.com", "risk_analyst")
    )  # ha transition ma non approve sugli incidenti
    assert c.get(f"{INC}{i['id']}/transitions/").data["transitions"] == []
    r = c.post(f"{INC}{i['id']}/transition/", {"to": "in_evaluation", "note": "x"}, format="json")
    assert r.status_code == 403
    r = adm.post(f"{INC}{i['id']}/transition/", {"to": "in_evaluation"}, format="json")
    assert r.data["code"] == "transition_note_required"
    r = adm.post(
        f"{INC}{i['id']}/transition/", {"to": "in_evaluation", "note": "ok"}, format="json"
    )
    assert r.status_code == 200
    d = adm.delete(f"{W}machines/incident/transitions/{k}/").data
    assert next(x for x in d["transitions"] if x["key"] == k)["override"] is None
    revs = Revision.objects.filter(entity_type="workflow:incident").order_by("created_at")
    assert [r.action for r in revs] == ["create", "delete"]
    i2 = mk_incident(adm)
    r = c.post(f"{INC}{i2['id']}/transition/", {"to": "in_evaluation"}, format="json")
    assert r.status_code == 200


def test_required_fields_and_segregation(adm):
    k = "received>in_progress"
    put(
        adm, "data_subject_request", k, {"required_fields": ["reference"], "segregation": "creator"}
    )
    p = mk_request(adm)
    r = adm.post(f"{P}requests/{p['id']}/transition/", {"to": "in_progress"}, format="json")
    assert (
        r.status_code == 400
        and r.data["code"] == "workflow_field_required"
        and r.data["field"] == "reference"
    )
    adm.patch(f"{P}requests/{p['id']}/", {"fields": {"reference": "RIF-1"}}, format="json")
    r = adm.post(f"{P}requests/{p['id']}/transition/", {"to": "in_progress"}, format="json")
    assert r.status_code == 403 and r.data["code"] == "workflow_segregation"  # l'admin l'ha creata
    other = make_user("ciso@example.com", "ciso")
    assert (
        client(other)
        .post(f"{P}requests/{p['id']}/transition/", {"to": "in_progress"}, format="json")
        .status_code
        == 200
    )


def test_designated_approvers_by_role(adm):
    i = mk_incident(adm)
    k = "new>in_evaluation"
    put(adm, "incident", k, {"permission": "approve", "approver_roles": ["risk_analyst"]})
    an = client(make_user("an@example.com", "risk_analyst"))
    assert [x["to"] for x in an.get(f"{INC}{i['id']}/transitions/").data["transitions"]] == [
        "in_evaluation"
    ]
    r = an.post(f"{INC}{i['id']}/transition/", {"to": "in_evaluation"}, format="json")
    assert r.status_code == 200
    # chi non è designato e non ha il permesso resta fuori
    i2 = mk_incident(adm)
    viewer = client(make_user("v@example.com", "viewer"))
    r = viewer.post(f"{INC}{i2['id']}/transition/", {"to": "in_evaluation"}, format="json")
    assert r.status_code in (403, 404)


def test_optional_transition_can_be_disabled_and_dead_ends_are_refused(adm):
    k = "fulfilled>open"
    put(adm, "inspection_request", k, {"enabled": False})
    d = adm.get(W + "machines/inspection_request/").data
    assert next(x for x in d["transitions"] if x["key"] == k)["effective"] == {"enabled": False}
    assert sm.get_machine("inspection_request").available("fulfilled") == []
    assert any(i["code"] == "state_terminal" and i["state"] == "fulfilled" for i in d["issues"])


def test_notification_and_action_effects(adm):
    from apps.notifications.models import Notification
    from apps.tasks.models import Action

    p = mk_request(adm)
    k = "received>in_progress"
    ciso = make_user("ciso@example.com", "ciso")
    put(
        adm,
        "data_subject_request",
        k,
        {
            "effects": [
                {
                    "type": "notify",
                    "roles": ["ciso"],
                    "title": {
                        "it": "Richiesta {code} presa in carico",
                        "en": "Request {code} taken",
                    },
                },
                {"type": "create_action", "title": {"it": "Rispondere a {code}"}, "due_days": 10},
            ],
            "label": {"it": "Prendi in carico"},
        },
    )
    t = adm.get(f"{P}requests/{p['id']}/transitions/").data["transitions"][0]
    assert t["label"] == {"it": "Prendi in carico", "en": "Prendi in carico"}
    assert (
        adm.post(
            f"{P}requests/{p['id']}/transition/", {"to": "in_progress"}, format="json"
        ).status_code
        == 200
    )
    n = Notification.objects.get(user=ciso, kind="state_change")
    assert n.title["it"].startswith("Richiesta RIC-001 presa") and f"open={p['id']}" in n.link
    a = Action.objects.get()
    assert a.name == "Rispondere a RIC-001" and a.origin_type == "data_subject_request"


def test_a_failing_effect_never_blocks_the_transition(adm, monkeypatch):
    p = mk_request(adm)
    k = "received>in_progress"
    put(
        adm,
        "data_subject_request",
        k,
        {"effects": [{"type": "create_action", "title": {"it": "x"}}]},
    )
    import apps.tasks.actions as ta

    monkeypatch.setattr(ta, "create_from_origin", lambda *a, **kw: 1 / 0)
    assert (
        adm.post(
            f"{P}requests/{p['id']}/transition/", {"to": "in_progress"}, format="json"
        ).status_code
        == 200
    )


def test_state_labels_history_export_import(adm):
    adm.put(
        f"{W}machines/dpia/labels/",
        {"labels": {"dpo_review": {"it": "Parere del Responsabile", "en": "DPO opinion"}}},
        format="json",
    )
    assert adm.get(W + "labels/").data == {
        "dpia": {"dpo_review": {"it": "Parere del Responsabile", "en": "DPO opinion"}}
    }
    assert client(make_user("v@example.com", "viewer")).get(W + "labels/").status_code == 200
    assert (
        adm.put(
            f"{W}machines/dpia/labels/", {"labels": {"boh": {"it": "x"}}}, format="json"
        ).status_code
        == 400
    )
    put(
        adm, "dpia", "draft>dpo_review", {"required_fields": ["dpo_opinion"], "note_required": True}
    )
    h = adm.get(f"{W}machines/dpia/history/").data["results"]
    assert {r["action"] for r in h} == {"create"} and len(h) == 2
    ex = adm.get(W + "export/").data
    assert len(ex["transitions"]) == 1 and len(ex["labels"]) == 1
    adm.delete(f"{W}machines/dpia/transitions/draft>dpo_review/")
    adm.put(f"{W}machines/dpia/labels/", {"labels": {"dpo_review": {}}}, format="json")
    assert WorkflowOverride.objects.count() == 0 and adm.get(W + "labels/").data == {}
    assert adm.post(W + "import/", ex, format="json").data == {"transitions": 1, "labels": 1}
    assert WorkflowOverride.objects.count() == 1
    # un file non valido non cambia nulla
    bad = {
        "version": 1,
        "transitions": [
            {"entity": "dpia", "transition": "dpo_review>concluded", "permission": "transition"}
        ],
        "labels": [],
    }
    assert adm.post(W + "import/", bad, format="json").status_code == 400
    assert WorkflowOverride.objects.count() == 1
    assert (
        adm.post(W + "import/", {"version": 9}, format="json").data["code"]
        == "workflow_import_invalid"
    )


def test_cache_follows_saves_and_sees_other_changes_after_ttl(adm, monkeypatch):
    k = "received>in_progress"
    assert sm.get_machine("data_subject_request").transitions[0].permission == "transition"
    put(adm, "data_subject_request", k, {"permission": "approve"})
    assert sm.get_machine("data_subject_request").transitions[0].permission == "approve"
    WorkflowOverride.objects.all().delete()  # altro processo: la cache locale resta fino alla scadenza
    assert sm.get_machine("data_subject_request").transitions[0].permission == "approve"
    monkeypatch.setattr(sm, "CACHE_SECONDS", -1)
    sm.invalidate()
    assert sm.get_machine("data_subject_request").transitions[0].permission == "transition"


def test_code_guards_still_run_with_overrides(adm):
    # il guard in codice (identità e riscontro) resta anche con un override attivo
    p = mk_request(adm)
    put(adm, "data_subject_request", "in_progress>fulfilled", {"note_required": True})
    adm.post(f"{P}requests/{p['id']}/transition/", {"to": "in_progress"}, format="json")
    r = adm.post(
        f"{P}requests/{p['id']}/transition/", {"to": "fulfilled", "note": "x"}, format="json"
    )
    assert r.status_code in (400, 409) and r.data["code"] == "request_identity_required"
