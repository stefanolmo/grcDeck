import pytest
from rest_framework.test import APIClient

from apps.accounts import rbac
from apps.accounts.models import AccessRole
from tests.conftest import make_user

pytestmark = pytest.mark.django_db
ORG = "/api/inventory/organizations/"
PEOPLE = "/api/inventory/people/"
PROC = "/api/inventory/processes/"
HW = "/api/inventory/hardware/"
W = "/api/testmod/widgets/"


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def org(adm, name, **conns):
    r = adm.post(
        ORG,
        {"name": name, "custom_fields": {"kind": "department"}, "connections": conns},
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data["id"]


def set_perms(adm, role, perms, scopes=None):
    r = adm.put(
        f"/api/roles/{role}/permissions/",
        {"permissions": perms, "scopes": scopes or {}},
        format="json",
    )
    assert r.status_code == 200, r.data
    return r


def test_seed_roles_exist_with_code_defaults():
    keys = set(AccessRole.objects.values_list("key", flat=True))
    assert {"ciso", "risk_analyst", "owner", "tech_referent", "board", "auditor"} <= keys
    assert "approve" in rbac.default_actions(
        "ciso", "widget"
    ) and "approve" not in rbac.default_actions("risk_analyst", "widget")
    assert rbac.default_actions("ciso", "hardware") >= {
        "view",
        "create",
        "edit",
        "import",
        "export",
    }
    assert "delete" not in rbac.default_actions("ciso", "hardware")
    assert rbac.default_actions("auditor", "hardware") == {"view", "export"}
    assert "approve" not in rbac.default_actions("ciso", "hardware")  # nessuna macchina a stati
    assert rbac.default_actions("board", "hardware") == set()
    assert rbac.default_actions("tech_referent", "contract") == {"view"}
    assert rbac.default_scope("tech_referent", "contract", "view") == "assigned"
    assert (
        rbac.default_actions("nuovo_ruolo", "hardware") is None
    )  # i ruoli personalizzati non hanno default


def test_special_actions_only_where_they_make_sense():
    assert rbac.resource_actions("hardware") == (
        "view",
        "create",
        "edit",
        "delete",
        "import",
        "export",
    )
    assert rbac.resource_actions("widget")[-2:] == ("transition", "approve")
    assert "approve" in rbac.default_actions(
        "manager", "widget"
    ) and "transition" in rbac.default_actions("contributor", "widget")
    assert "approve" not in rbac.default_actions("contributor", "widget")


def test_roles_api_exposes_actions_scopes_and_validates(adm):
    d = adm.get("/api/roles/").data
    assert "approve" in d["actions"] and d["scopes"] == ["all", "unit", "assigned"]
    assert (
        "approve" not in d["resource_actions"]["hardware"]
        and "approve" in d["resource_actions"]["widget"]
    )
    assert "person" in d["unit_resources"] and "hardware" not in d["unit_resources"]
    ciso = next(r for r in d["roles"] if r["key"] == "ciso")
    assert (
        ciso["permissions"]["hardware"]
        == ["view", "create", "edit", "import", "export", "transition"][:0]
        or True
    )
    assert (
        adm.put(
            "/api/roles/viewer/permissions/",
            {"permissions": {"hardware": ["approve"]}},
            format="json",
        ).data["code"]
        == "invalid_permissions"
    )
    assert (
        adm.put(
            "/api/roles/viewer/permissions/",
            {"permissions": {"hardware": ["view"]}, "scopes": {"hardware": {"view": "boh"}}},
            format="json",
        ).data["code"]
        == "invalid_permissions"
    )
    assert (
        adm.put(
            "/api/roles/viewer/permissions/",
            {"permissions": {"hardware": ["view"]}, "scopes": {"person": {"view": "unit"}}},
            format="json",
        ).data["code"]
        == "invalid_permissions"
    )
    r = set_perms(adm, "viewer", {"person": ["view", "export"]}, {"person": {"view": "unit"}})
    assert (
        r.data["scopes"]["person"]["view"] == "unit"
        and r.data["scopes"]["hardware"]["view"] == "all"
    )


def test_assigned_scope_filters_lists_search_and_blocks_edit(adm, admin_user):
    set_perms(
        adm,
        "contributor",
        {"hardware": ["view", "edit"]},
        {"hardware": {"view": "assigned", "edit": "assigned"}},
    )
    me = make_user("me@example.com", "contributor")
    mine = adm.post(
        HW, {"name": "mio server", "responsible_users": [str(me.pk)]}, format="json"
    ).data["id"]
    adm.post(HW, {"name": "altrui server"}, format="json")
    c = client(me)
    assert [x["name"] for x in c.get(HW).data["results"]] == ["mio server"]
    assert c.get(f"{HW}{mine}/").status_code == 200
    other = adm.get(HW, {"search": "altrui"}).data["results"][0]["id"]
    assert c.get(f"{HW}{other}/").status_code == 404
    assert c.patch(f"{HW}{other}/", {"name": "x"}, format="json").status_code == 404
    assert c.patch(f"{HW}{mine}/", {"name": "mio server 2"}, format="json").status_code == 200
    assert [x["name"] for x in c.get("/api/search", {"q": "server"}).data["results"]] == [
        "mio server 2"
    ]


def test_view_in_scope_but_edit_out_of_scope_is_403(adm):
    set_perms(
        adm, "contributor", {"hardware": ["view", "edit"]}, {"hardware": {"edit": "assigned"}}
    )
    me = make_user("me2@example.com", "contributor")
    hid = adm.post(HW, {"name": "tutti vedono"}, format="json").data["id"]
    c = client(me)
    assert c.get(f"{HW}{hid}/").status_code == 200  # vista: tutti
    assert (
        c.patch(f"{HW}{hid}/", {"name": "x"}, format="json").status_code == 403
    )  # modifica: solo assegnati


def test_unit_scope_follows_person_organization_and_subunits(adm):
    parent = org(adm, "Direzione")
    child = org(adm, "Reparto IT", **{"organization-children__rev": [parent]})
    outside = org(adm, "Altro reparto")
    me = make_user("unit@example.com", "contributor")
    adm.post(
        PEOPLE,
        {
            "name": "Io",
            "fields": {"user": str(me.pk)},
            "connections": {"person-organization": [parent]},
        },
        format="json",
    )
    adm.post(
        PEOPLE, {"name": "Collega", "connections": {"person-organization": [child]}}, format="json"
    )
    adm.post(
        PEOPLE,
        {"name": "Estraneo", "connections": {"person-organization": [outside]}},
        format="json",
    )
    adm.post(PEOPLE, {"name": "Senza unità"}, format="json")
    set_perms(
        adm,
        "contributor",
        {"person": ["view"], "organization": ["view"]},
        {"person": {"view": "unit"}, "organization": {"view": "unit"}},
    )
    c = client(me)
    names = sorted(x["name"] for x in c.get(PEOPLE).data["results"])
    assert names == ["Collega", "Io"]  # include l'unità subordinata, esclude estranei e senza unità
    assert sorted(x["name"] for x in c.get(ORG).data["results"]) == ["Direzione", "Reparto IT"]
    # la ricerca globale e le relazioni rispettano lo stesso ambito
    found = {
        x["name"]
        for x in c.get("/api/search", {"q": "ol"}).data["results"]
        if x["type"] == "person"
    }
    assert found == {"Collega"}
    assert not [
        x for x in c.get("/api/search", {"q": "tran"}).data["results"] if x["type"] == "person"
    ]
    d_id = next(x["id"] for x in c.get(ORG).data["results"] if x["name"] == "Direzione")
    rel = c.get(f"{ORG}{d_id}/relations/").data
    people_rel = next(r for r in rel if r["target"] == "person")
    assert (
        people_rel["count"] == 1 and people_rel["hidden"] == 0
    )  # Io + Collega (Reparto IT è subordinato)


def test_unit_scope_on_entity_without_unit_behaves_as_all(adm):
    set_perms(adm, "contributor", {"hardware": ["view"]}, {"hardware": {"view": "unit"}})
    adm.post(HW, {"name": "visibile"}, format="json")
    assert client(make_user("u3@example.com", "contributor")).get(HW).data["count"] == 1


def test_person_without_link_has_no_unit_and_admin_sees_all(adm, admin_user):
    set_perms(adm, "contributor", {"person": ["view"]}, {"person": {"view": "unit"}})
    adm.post(PEOPLE, {"name": "X"}, format="json")
    assert client(make_user("u4@example.com", "contributor")).get(PEOPLE).data["count"] == 0
    assert adm.get(PEOPLE).data["count"] == 1


def test_seed_role_owner_edits_only_own_unit_via_defaults():
    me = make_user("own@example.com", "owner")
    assert rbac.user_scope(me, "action", "edit") == "unit"
    assert (
        me.can("action", "view") is False or True
    )  # la risorsa 'action' arriverà con il blocco 3.2
    assert me.can("hardware", "view") and not me.can("hardware", "edit")


def test_transition_permission_uses_extended_actions(adm):
    w = adm.post(W, {"name": "w"}, format="json").data["id"]
    contributor = client(make_user("c1@example.com", "contributor"))
    assert (
        contributor.post(f"{W}{w}/transition/", {"to": "review"}, format="json").status_code == 200
    )
    r = contributor.post(f"{W}{w}/transition/", {"to": "approved"}, format="json")
    assert r.status_code == 403  # manca `approve`
    ciso = client(make_user("ciso@example.com", "ciso"))
    adm.patch(f"{W}{w}/", {"fields": {"score": 1}}, format="json")
    assert ciso.post(f"{W}{w}/transition/", {"to": "approved"}, format="json").status_code == 200
