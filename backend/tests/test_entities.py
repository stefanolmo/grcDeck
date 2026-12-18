import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.accounts.models import AccessRole, Role
from apps.entities.models import Connection, Revision

from .conftest import make_user

pytestmark = pytest.mark.django_db
ASSETS = "/api/inventory/hardware/"
SYSTEMS = "/api/inventory/software/"


@pytest.fixture
def adm(admin_user):
    client = APIClient()  # client dedicato: `api`/`auth_client` sono un altro oggetto
    client.force_authenticate(admin_user)
    return client


def mk(client, url=ASSETS, name="Server", **extra):
    r = client.post(url, {"name": name, **extra}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def field(client, **kw):
    body = {
        "entity_type": "hardware",
        "labels": {"it": "Criticità", "en": "Criticality"},
        "type": "select",
        "options": [
            {"value": "high", "labels": {"it": "Alta", "en": "High"}},
            {"value": "low", "labels": {"it": "Bassa", "en": "Low"}},
        ],
        **kw,
    }
    r = client.post("/api/custom-fields/", body, format="json")
    assert r.status_code == 201, r.data
    return r.data


# ---------------------------------------------------------------- CRUD, id, permessi
def test_create_assigns_incremental_ids_and_first_version(adm):
    a, b = mk(adm, name="A"), mk(adm, name="B")
    assert (a["incremental_id"], b["incremental_id"]) == (1, 2)
    assert a["version"] == 1
    assert Revision.objects.filter(entity_id=a["id"], action="create").count() == 1
    assert mk(adm, SYSTEMS, "S")["incremental_id"] == 1  # contatore per tipo


def test_viewer_can_read_not_write(adm, auth_client):
    mk(adm)
    assert auth_client.get(ASSETS).status_code == 200
    assert auth_client.post(ASSETS, {"name": "x"}, format="json").status_code == 403


def test_contributor_cannot_delete_manager_can(adm, api):
    a = mk(adm)
    api.force_authenticate(make_user("c@example.com", Role.CONTRIBUTOR))
    assert api.patch(f"{ASSETS}{a['id']}/", {"name": "n"}, format="json").status_code == 200
    assert api.delete(f"{ASSETS}{a['id']}/").status_code == 403
    api.force_authenticate(make_user("m@example.com", Role.MANAGER))
    assert api.delete(f"{ASSETS}{a['id']}/").status_code == 204


def test_unauthenticated_rejected(api):
    assert api.get(ASSETS).status_code in (401, 403)


def test_name_required_and_trimmed(adm):
    assert adm.post(ASSETS, {"name": "  "}, format="json").status_code == 400
    assert mk(adm, name="  Foo  ")["name"] == "Foo"


def test_responsible_users(adm, admin_user):
    a = mk(adm, responsible_users=[str(admin_user.pk)])
    assert a["responsible_users"][0]["email"] == "admin@example.com"
    r = adm.post(ASSETS, {"name": "x", "responsible_users": [str(uuid.uuid4())]}, format="json")
    assert r.status_code == 400


# ---------------------------------------------------------------- custom fields
def test_custom_field_definition_admin_only_and_rules(adm, auth_client):
    assert auth_client.post("/api/custom-fields/", {}, format="json").status_code == 403
    d = field(adm)
    assert d["name"].startswith("criticality-") and len(d["name"]) == len("criticality-") + 8
    # type/entity_type immutabili, niente DELETE
    assert (
        adm.patch(f"/api/custom-fields/{d['id']}/", {"type": "text"}, format="json").status_code
        == 400
    )
    assert adm.delete(f"/api/custom-fields/{d['id']}/").status_code == 405
    # select senza opzioni, valore di default non valido, tipo non select con opzioni
    base = {"entity_type": "hardware", "labels": {"it": "X"}}
    assert (
        adm.post("/api/custom-fields/", {**base, "type": "select"}, format="json").status_code
        == 400
    )
    bad_default = {
        **base,
        "type": "select",
        "default": "nope",
        "options": [{"value": "a", "labels": {"it": "A"}}],
    }
    assert adm.post("/api/custom-fields/", bad_default, format="json").status_code == 400
    with_opts = {**base, "type": "text", "options": [{"value": "a", "labels": {}}]}
    assert adm.post("/api/custom-fields/", with_opts, format="json").status_code == 400
    assert (
        adm.post(
            "/api/custom-fields/", {**base, "entity_type": "nope", "type": "text"}, format="json"
        ).status_code
        == 400
    )


@pytest.mark.parametrize(
    "type_,good,bad",
    [
        ("text", "ciao", 5),
        ("long_text", "a\nb", ["x"]),
        ("number", 3.5, "3"),
        ("number", 7, True),
        ("date", "2026-05-01", "01/05/2026"),
        ("checkbox", True, "yes"),
        ("link", "https://example.com/x", "javascript:alert(1)"),
    ],
)
def test_custom_field_types(adm, type_, good, bad):
    d = field(adm, type=type_, options=[], labels={"it": "F"})
    n = d["name"]
    a = mk(adm, custom_fields={n: good})
    assert a["custom_fields"][n] == good
    r = adm.patch(f"{ASSETS}{a['id']}/", {"custom_fields": {n: bad}}, format="json")
    assert r.status_code == 400 and r.data["code"] == "invalid_custom_field"
    assert r.data["field"] == n


def test_select_and_multiselect_validation(adm):
    s = field(adm)["name"]
    m = field(adm, type="multi_select", labels={"it": "Tag"})["name"]
    a = mk(adm, custom_fields={s: "high", m: ["low", "high", "low"]})
    assert a["custom_fields"][s] == "high" and a["custom_fields"][m] == ["low", "high"]
    assert (
        adm.patch(f"{ASSETS}{a['id']}/", {"custom_fields": {s: "zzz"}}, format="json").status_code
        == 400
    )
    assert (
        adm.patch(f"{ASSETS}{a['id']}/", {"custom_fields": {m: ["zzz"]}}, format="json").status_code
        == 400
    )


def test_unknown_custom_field_rejected(adm):
    r = adm.post(ASSETS, {"name": "x", "custom_fields": {"ghost": 1}}, format="json")
    assert r.status_code == 400 and r.data["code"] == "unknown_custom_field"


def test_required_default_and_clearing(adm):
    req = field(adm, required=True)["name"]
    assert adm.post(ASSETS, {"name": "x"}, format="json").status_code == 400  # manca l'obbligatorio
    opt = field(adm, type="text", options=[], labels={"it": "Note"}, default="n/d")["name"]
    a = mk(adm, custom_fields={req: "low"})
    assert a["custom_fields"][opt] == "n/d"  # default applicato in creazione
    # update che non tocca il campo obbligatorio: ok; svuotarlo: no
    assert adm.patch(f"{ASSETS}{a['id']}/", {"name": "y"}, format="json").status_code == 200
    assert (
        adm.patch(f"{ASSETS}{a['id']}/", {"custom_fields": {req: None}}, format="json").status_code
        == 400
    )
    r = adm.patch(f"{ASSETS}{a['id']}/", {"custom_fields": {opt: None}}, format="json")
    assert r.data["custom_fields"][opt] is None


def test_inactive_field_hidden_but_value_kept(adm):
    d = field(adm, type="text", options=[], labels={"it": "Seriale"})
    a = mk(adm, custom_fields={d["name"]: "SN1"})
    adm.patch(f"/api/custom-fields/{d['id']}/", {"is_active": False}, format="json")
    got = adm.get(f"{ASSETS}{a['id']}/").data
    assert d["name"] not in got["custom_fields"]
    adm.patch(f"/api/custom-fields/{d['id']}/", {"is_active": True}, format="json")
    assert adm.get(f"{ASSETS}{a['id']}/").data["custom_fields"][d["name"]] == "SN1"


def test_custom_field_scoped_to_entity_type(adm):
    n = field(adm, type="text", options=[], labels={"it": "Solo asset"})["name"]
    r = adm.post(SYSTEMS, {"name": "S", "custom_fields": {n: "x"}}, format="json")
    assert r.status_code == 400


# ---------------------------------------------------------------- connections
def test_connections_both_directions_and_replace(adm):
    a1, a2 = mk(adm, name="A1"), mk(adm, name="A2")
    s = mk(adm, SYSTEMS, "S", connections={"software-hardware": [a1["id"], a2["id"]]})
    assert sorted(s["connections"]["software-hardware"]) == sorted([a1["id"], a2["id"]])
    # il lato inverso (tipo diverso) usa lo stesso nome e mostra il sistema
    assert adm.get(f"{ASSETS}{a1['id']}/").data["connections"]["software-hardware"] == [s["id"]]
    # sostituzione e chiavi omesse invariate
    r = adm.patch(
        f"{SYSTEMS}{s['id']}/", {"connections": {"software-hardware": [a1["id"]]}}, format="json"
    )
    assert r.data["connections"]["software-hardware"] == [a1["id"]]
    r = adm.patch(f"{SYSTEMS}{s['id']}/", {"name": "S2"}, format="json")
    assert r.data["connections"]["software-hardware"] == [a1["id"]]
    # si può impostare anche dal lato inverso
    adm.patch(
        f"{ASSETS}{a2['id']}/", {"connections": {"software-hardware": [s["id"]]}}, format="json"
    )
    assert Connection.objects.filter(to_id=a2.get("id")).count() == 1
    adm.patch(f"{SYSTEMS}{s['id']}/", {"connections": {"software-hardware": []}}, format="json")
    assert Connection.objects.count() == 0


def test_connection_errors(adm):
    a = mk(adm)
    sid = mk(adm, SYSTEMS, "S0")["id"]
    r = adm.patch(f"{SYSTEMS}{sid}/", {"connections": {"ghost": []}}, format="json")
    assert r.status_code == 400 and r.data["code"] == "unknown_connection"
    r = adm.patch(f"{SYSTEMS}{sid}/", {"connections": {"software-hardware": "x"}}, format="json")
    assert r.status_code == 400  # forma non valida: respinta dal serializer
    r = adm.patch(
        f"{SYSTEMS}{sid}/", {"connections": {"software-hardware": ["not-a-uuid"]}}, format="json"
    )
    assert r.status_code == 400 and r.data["code"] == "invalid_connection_value"
    s = mk(adm, SYSTEMS, "S")
    r = adm.patch(
        f"{SYSTEMS}{s['id']}/",
        {"connections": {"software-hardware": [str(uuid.uuid4())]}},
        format="json",
    )
    assert r.data["code"] == "unknown_connection_target"
    # un'entità del tipo sbagliato non è un target valido
    r = adm.patch(
        f"{SYSTEMS}{s['id']}/", {"connections": {"software-hardware": [s["id"]]}}, format="json"
    )
    assert r.status_code == 400
    assert a["id"]


def test_hierarchy_children_parents_and_cycles(adm):
    root, mid, leaf = (mk(adm, name=n) for n in ("root", "mid", "leaf"))
    adm.patch(
        f"{ASSETS}{root['id']}/", {"connections": {"hardware-children": [mid["id"]]}}, format="json"
    )
    adm.patch(
        f"{ASSETS}{mid['id']}/", {"connections": {"hardware-children": [leaf["id"]]}}, format="json"
    )
    got = adm.get(f"{ASSETS}{mid['id']}/").data["connections"]
    assert got["hardware-children"] == [leaf["id"]] and got["hardware-children__rev"] == [
        root["id"]
    ]
    # autoreferenza e cicli (diretto e indiretto, da entrambi i lati)
    p = f"{ASSETS}{leaf['id']}/"
    assert (
        adm.patch(p, {"connections": {"hardware-children": [leaf["id"]]}}, format="json").data[
            "code"
        ]
        == "connection_self"
    )
    assert (
        adm.patch(p, {"connections": {"hardware-children": [root["id"]]}}, format="json").data[
            "code"
        ]
        == "connection_cycle"
    )
    assert (
        adm.patch(
            f"{ASSETS}{root['id']}/",
            {"connections": {"hardware-children__rev": [leaf["id"]]}},
            format="json",
        ).data["code"]
        == "connection_cycle"
    )


def test_delete_removes_connections_and_records_revision(adm):
    a = mk(adm)
    s = mk(adm, SYSTEMS, "S", connections={"software-hardware": [a["id"]]})
    assert adm.delete(f"{ASSETS}{a['id']}/").status_code == 204
    assert Connection.objects.count() == 0
    assert adm.get(f"{SYSTEMS}{s['id']}/").data["connections"]["software-hardware"] == []
    assert Revision.objects.filter(entity_id=a["id"], action="delete").exists()


def test_connection_definition_admin(adm, auth_client):
    body = {
        "from_type": "hardware",
        "to_type": "process",
        "forward_labels": {"it": "Usato da", "en": "Used by"},
        "reverse_labels": {"it": "Usa", "en": "Uses"},
    }
    assert auth_client.post("/api/connection-definitions/", body, format="json").status_code == 403
    r = adm.post("/api/connection-definitions/", body, format="json")
    assert r.status_code == 201
    name = r.data["name"]
    a = mk(adm)
    p = mk(adm, "/api/inventory/processes/", "P", connections={name: [a["id"]]})
    assert p["connections"][name] == [a["id"]]
    assert adm.delete(f"/api/connection-definitions/{r.data['id']}/").status_code == 204
    assert Connection.objects.count() == 0
    # definizioni di sistema non cancellabili; hierarchical solo same-type
    sysdef = adm.get("/api/connection-definitions/").data[0]
    assert adm.delete(f"/api/connection-definitions/{sysdef['id']}/").status_code == 403
    bad = {**body, "hierarchical": True}
    assert adm.post("/api/connection-definitions/", bad, format="json").status_code == 400
    assert (
        adm.post(
            "/api/connection-definitions/", {**body, "to_type": "nope"}, format="json"
        ).status_code
        == 400
    )


# ---------------------------------------------------------------- storico e concorrenza
def test_history_versions_and_noop(adm):
    a = mk(adm, name="v1")
    url = f"{ASSETS}{a['id']}/"
    r = adm.patch(url, {"name": "v2"}, format="json")
    assert r.data["version"] == 2
    assert adm.patch(url, {"name": "v2"}, format="json").data["version"] == 2  # nessun cambiamento
    adm.patch(url, {"description": "d"}, format="json")
    hist = adm.get(f"{url}history/").data
    assert [h["version"] for h in hist] == [3, 2, 1]
    assert hist[1]["changes"] == ["name"] and hist[0]["changes"] == ["description"]
    snap = adm.get(f"{url}history/2/").data["snapshot"]
    assert snap["name"] == "v2" and snap["description"] == ""
    assert adm.get(f"{url}history/99/").status_code == 404


def test_history_tracks_custom_fields_and_connections(adm):
    n = field(adm, type="text", options=[], labels={"it": "Seriale"})["name"]
    a = mk(adm)
    s = mk(adm, SYSTEMS, "S")
    adm.patch(
        f"{ASSETS}{a['id']}/",
        {"custom_fields": {n: "X"}, "connections": {"software-hardware": [s["id"]]}},
        format="json",
    )
    ch = adm.get(f"{ASSETS}{a['id']}/history/").data[0]["changes"]
    assert f"custom_fields.{n}" in ch and "connections.software-hardware" in ch


def test_optimistic_locking(adm):
    a = mk(adm)
    url = f"{ASSETS}{a['id']}/"
    assert adm.patch(url, {"name": "b", "version": 1}, format="json").status_code == 200
    r = adm.patch(url, {"name": "c", "version": 1}, format="json")
    assert (
        r.status_code == 409
        and r.data["code"] == "edit_conflict"
        and r.data["current_version"] == 2
    )


# ---------------------------------------------------------------- ricerca e filtri
def test_search_filters_ordering_pagination(adm):
    n = field(adm)["name"]
    a = mk(adm, name="Alpha server", custom_fields={n: "high"})
    b = mk(adm, name="Beta laptop", custom_fields={n: "low"})
    s = mk(adm, SYSTEMS, "Sys", connections={"software-hardware": [b["id"]]})
    ids = lambda r: [x["id"] for x in r.data["results"]]  # noqa: E731
    assert ids(adm.get(ASSETS, {"search": "alpha"})) == [a["id"]]
    assert ids(adm.get(ASSETS, {"search": "#2"})) == [b["id"]]
    assert ids(adm.get(ASSETS, {f"cf.{n}": "low"})) == [b["id"]]
    assert ids(adm.get(ASSETS, {"connected_to": f"software:{s['id']}"})) == [b["id"]]
    assert ids(adm.get(ASSETS, {"ordering": "-name"})) == [b["id"], a["id"]]
    assert adm.get(ASSETS, {"page_size": 1}).data["count"] == 2
    for bad in (
        {"ordering": "password"},
        {"cf.ghost": "1"},
        {"connected_to": "junk"},
        {"updated_after": "yesterday"},
    ):
        assert adm.get(ASSETS, bad).status_code == 400
    assert adm.get(ASSETS, {"updated_after": "2999-01-01T00:00:00Z"}).data["count"] == 0


# ---------------------------------------------------------------- file
def upload(client, name="doc.txt", content=b"hello", ctype="text/plain"):
    return client.post(
        "/api/files/", {"file": SimpleUploadedFile(name, content, ctype)}, format="multipart"
    )


def test_file_upload_download_and_field(adm, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    r = upload(adm)
    assert r.status_code == 201 and r.data["name"] == "doc.txt" and r.data["size"] == 5
    fid = r.data["id"]
    dl = adm.get(f"/api/files/{fid}/download")
    assert dl.status_code == 200 and b"".join(dl.streaming_content) == b"hello"
    assert "attachment" in dl["Content-Disposition"] and dl["X-Content-Type-Options"] == "nosniff"
    n = field(adm, type="file", options=[], labels={"it": "Evidenza"})["name"]
    a = mk(adm, custom_fields={n: [fid]})
    assert a["custom_fields"][n][0]["name"] == "doc.txt"
    r = adm.patch(f"{ASSETS}{a['id']}/", {"custom_fields": {n: [str(uuid.uuid4())]}}, format="json")
    assert r.status_code == 400


def test_file_limits_and_auth(adm, api, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.MAX_UPLOAD_MB = 1
    assert upload(adm, content=b"x" * (1024 * 1024 + 1)).data["code"] == "file_too_large"
    assert upload(adm, content=b"").data["code"] == "file_empty"
    assert adm.post("/api/files/", {}, format="multipart").data["code"] == "file_required"
    name = upload(adm, name="../../etc/passwd").data["name"]
    assert "/" not in name
    api.force_authenticate(None)
    assert upload(api).status_code in (401, 403)


# ---------------------------------------------------------------- RBAC e meta
def test_roles_api_matrix_and_overrides(adm, api):
    r = adm.get("/api/roles/")
    keys = [x["key"] for x in r.data["roles"]]
    assert keys[:4] == ["viewer", "contributor", "manager", "admin"]
    assert "hardware" in r.data["resources"] and "risk_scenario" in r.data["resources"]
    viewer = next(x for x in r.data["roles"] if x["key"] == "viewer")
    assert (
        viewer["permissions"]["hardware"] == ["view"] and viewer["permissions"]["workflows"] == []
    )
    # override: il viewer può creare asset ma non vedere i sistemi (view auto-aggiunta per create)
    r = adm.put(
        "/api/roles/viewer/permissions/",
        {"permissions": {"hardware": ["create"], "software": []}},
        format="json",
    )
    assert (
        r.data["permissions"]["hardware"] == ["view", "create"]
        and r.data["permissions"]["software"] == []
    )
    viewer_user = make_user("v@example.com", Role.VIEWER)
    api.force_authenticate(viewer_user)
    assert api.post(ASSETS, {"name": "x"}, format="json").status_code == 201
    assert api.get(SYSTEMS).status_code == 403
    assert api.delete(f"{ASSETS}{api.get(ASSETS).data['results'][0]['id']}/").status_code == 403


def test_roles_validation_and_protection(adm, auth_client):
    assert auth_client.get("/api/roles/").status_code == 403
    assert (
        adm.put("/api/roles/admin/permissions/", {"permissions": {}}, format="json").status_code
        == 403
    )
    for bad in ({"hardware": ["fly"]}, {"nope": ["view"]}, "x"):
        r = adm.put("/api/roles/viewer/permissions/", {"permissions": bad}, format="json")
        assert r.status_code == 400
    assert adm.delete("/api/roles/viewer/").status_code == 403


def test_custom_role_lifecycle(adm, api):
    r = adm.post("/api/roles/", {"key": "custom_rev", "name": "Auditor"}, format="json")
    assert r.status_code == 201 and r.data["is_system"] is False
    assert all(a == [] for a in r.data["permissions"].values())  # nessun default
    assert (
        adm.post("/api/roles/", {"key": "custom_rev", "name": "x"}, format="json").status_code
        == 400
    )
    assert (
        adm.post("/api/roles/", {"key": "Bad Key", "name": "x"}, format="json").status_code == 400
    )
    adm.put(
        "/api/roles/custom_rev/permissions/", {"permissions": {"hardware": ["view"]}}, format="json"
    )
    u = adm.post(
        "/api/users/",
        {"email": "aud@example.com", "role": "custom_rev", "password": "Another-long-pass-12"},
        format="json",
    )
    assert u.status_code == 201
    assert (
        adm.post(
            "/api/users/",
            {"email": "z@example.com", "role": "ghost", "password": "Another-long-pass-12"},
            format="json",
        ).status_code
        == 400
    )
    api.force_authenticate(make_user("aud2@example.com", "custom_rev"))
    assert api.get(ASSETS).status_code == 200 and api.get(SYSTEMS).status_code == 403
    mods = [m["key"] for m in api.get("/api/modules").data]
    assert "inventory" in mods and "risk" not in mods and "dashboard" in mods
    assert adm.delete("/api/roles/custom_rev/").status_code == 409  # ha utenti
    AccessRole.objects.get(key="custom_rev")


def test_meta_reflects_permissions_fields_and_connections(adm, auth_client):
    field(adm, type="text", options=[], labels={"it": "Seriale"})
    m = auth_client.get("/api/meta").data["entities"]
    asset = next(e for e in m if e["key"] == "hardware")
    assert asset["permissions"] == ["view"] and asset["path"] == "/inventory/hardware"
    assert asset["custom_fields"][0]["labels"]["it"] == "Seriale"
    keys = {c["key"] for c in asset["connections"]}
    assert {"hardware-children", "hardware-children__rev", "software-hardware"} <= keys
    inventory = [e["key"] for e in m if e["module"] == "inventory"]
    assert inventory == [  # l'ordine è quello delle schede
        "system",
        "hardware",
        "software",
        "network",
        "person",
        "site",
        "organization",
        "process",
        "contract",
        "data",
        "flow",
    ]


def test_ids_filter_and_user_directory(adm, auth_client):
    a, b = mk(adm, name="A"), mk(adm, name="B")
    r = adm.get(ASSETS, {"ids": f"{a['id']},{b['id']}"})
    assert r.data["count"] == 2
    assert adm.get(ASSETS, {"ids": "zzz"}).status_code == 400
    d = auth_client.get("/api/directory/users")  # anche un viewer può leggerla
    assert d.status_code == 200 and {"id", "email", "full_name"} <= set(d.data[0])


# ---------------------------------------------------------------- tono delle opzioni, ricerca globale, relazioni
def test_option_tone_is_validated_and_exposed(adm, auth_client):
    opts = [
        {"value": "low", "labels": {"it": "Bassa"}, "tone": "ok"},
        {"value": "high", "labels": {"it": "Alta"}, "tone": "critical"},
        {"value": "none", "labels": {"it": "Nessuna"}},
    ]
    d = field(adm, options=opts)
    assert [o.get("tone") for o in d["options"]] == ["ok", "critical", None]
    meta = auth_client.get("/api/meta").data["entities"]
    asset = next(e for e in meta if e["key"] == "hardware")
    assert asset["custom_fields"][0]["options"][1]["tone"] == "critical"
    bad = [{"value": "x", "labels": {"it": "X"}, "tone": "purple"}]
    r = adm.post(
        "/api/custom-fields/",
        {"entity_type": "hardware", "labels": {"it": "Z"}, "type": "select", "options": bad},
        format="json",
    )
    assert r.status_code == 400


def test_global_search_respects_permissions_and_limits(adm, api):
    for i in range(7):
        mk(adm, name=f"Server rack {i}")
    mk(adm, SYSTEMS, "Server virtuale")
    r = adm.get("/api/search", {"q": "server"})
    by_type = {}
    for x in r.data["results"]:
        by_type.setdefault(x["type"], []).append(x)
    assert len(by_type["hardware"]) == 5 and len(by_type["software"]) == 1  # tetto per tipo
    assert by_type["hardware"][0]["path"] == "/inventory/hardware"
    assert adm.get("/api/search", {"q": "s"}).data["results"] == []  # almeno 2 caratteri
    assert adm.get("/api/search", {"q": "#1"}).data["results"][0]["incremental_id"] == 1
    # un utente senza vista sui sistemi non li vede nei risultati
    adm.put("/api/roles/viewer/permissions/", {"permissions": {"software": []}}, format="json")
    api.force_authenticate(make_user("v@example.com", Role.VIEWER))
    types = {x["type"] for x in api.get("/api/search", {"q": "server"}).data["results"]}
    assert types == {"hardware"}
    api.force_authenticate(None)
    assert api.get("/api/search", {"q": "server"}).status_code in (401, 403)


def test_relations_lists_named_items_and_hides_restricted_types(adm, api):
    a1, a2 = mk(adm, name="Alpha"), mk(adm, name="Beta")
    s = mk(adm, SYSTEMS, "ERP", connections={"software-hardware": [a1["id"], a2["id"]]})
    rel = adm.get(f"{SYSTEMS}{s['id']}/relations/").data
    assert len(rel) == 1 and rel[0]["key"] == "software-hardware" and rel[0]["count"] == 2
    assert [i["name"] for i in rel[0]["items"]] == ["Alpha", "Beta"]  # ordinati per nome
    assert rel[0]["items"][0]["path"] == "/inventory/hardware" and rel[0]["hidden"] == 0
    # lato inverso, stesso nome
    back = adm.get(f"{ASSETS}{a1['id']}/relations/").data
    assert back[0]["forward"] is False and back[0]["items"][0]["name"] == "ERP"
    # senza permesso di vista sugli asset: solo il conteggio, nessun nome
    adm.put("/api/roles/viewer/permissions/", {"permissions": {"hardware": []}}, format="json")
    api.force_authenticate(make_user("v2@example.com", Role.VIEWER))
    hidden = api.get(f"{SYSTEMS}{s['id']}/relations/").data[0]
    assert hidden["items"] == [] and hidden["hidden"] == 2 and "Alpha" not in str(hidden)
    # nessuna relazione: elenco vuoto
    assert adm.get(f"{ASSETS}{mk(adm, name='Solo')['id']}/relations/").data == []
