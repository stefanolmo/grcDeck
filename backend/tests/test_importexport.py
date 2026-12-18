import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from apps.catalogs import queries
from apps.entities.models import CustomFieldDefinition, Revision
from tests.conftest import make_user

pytestmark = pytest.mark.django_db
IE = "/api/importexport/"
HW = "/api/inventory/hardware/"


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def csv_file(text, name="f.csv"):
    return SimpleUploadedFile(name, text.encode("utf-8"), content_type="text/csv")


def xlsx_file(headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile("f.xlsx", buf.getvalue())


def preview(c, key, f, **extra):
    return c.post(f"{IE}{key}/preview/", {"file": f, **extra}, format="multipart")


def confirm(c, job, **body):
    return c.post(f"{IE}jobs/{job}/confirm/", body, format="json")


def test_profiles_listing_by_permission(adm):
    keys = {p["key"] for p in adm.get(f"{IE}profiles/").data}
    assert "entity:hardware" in keys and "catalog:impact_scale" in keys
    viewer = APIClient()
    viewer.force_authenticate(make_user("v@example.com"))
    assert viewer.get(f"{IE}profiles/").data == []  # viewer: né import né export
    assert preview(viewer, "entity:hardware", csv_file("nome\nX\n")).status_code == 403
    assert viewer.get(f"{IE}entity:hardware/export/").status_code == 403


def test_preview_does_not_write_confirm_does_and_second_import_is_idempotent(adm):
    f = "nome;descrizione\nServer A;primo\nServer B;secondo\n"
    r = preview(adm, "entity:hardware", csv_file(f))
    assert (
        r.status_code == 201
        and r.data["summary"]["created"] == 2
        and r.data["summary"]["error"] == 0
    )
    assert adm.get(HW).data["count"] == 0  # l'anteprima non scrive
    job = r.data["id"]
    done = confirm(adm, job)
    assert (
        done.status_code == 200 and done.data["status"] == "done" and adm.get(HW).data["count"] == 2
    )
    assert confirm(adm, job).data["code"] == "import_already_done"
    # secondo import dello stesso file con i codici esportati: nessuna modifica
    exp = adm.get(f"{IE}entity:hardware/export/", {"fmt": "csv"})
    assert exp.status_code == 200 and exp["Content-Disposition"].endswith('.csv"')
    text = exp.content.decode("utf-8-sig")
    r2 = preview(adm, "entity:hardware", csv_file(text))
    assert r2.data["summary"]["unchanged"] == 2 and r2.data["summary"]["created"] == 0
    assert adm.get(HW).data["count"] == 2
    assert Revision.objects.filter(entity_type="hardware").count() == 2  # nessuna revisione in più


def test_upsert_updates_by_code_and_new_only_skips(adm):
    adm.post(HW, {"name": "Vecchio"}, format="json")
    f = "codice,nome\nHW-001,Nuovo nome\n,Altro\n"
    r = preview(adm, "entity:hardware", csv_file(f))
    assert (r.data["summary"]["updated"], r.data["summary"]["created"]) == (1, 1)
    r = preview(adm, "entity:hardware", csv_file(f), mode="new_only")
    assert (r.data["summary"]["skipped"], r.data["summary"]["created"]) == (1, 1)
    confirm(adm, preview(adm, "entity:hardware", csv_file(f)).data["id"])
    assert sorted(x["name"] for x in adm.get(HW).data["results"]) == ["Altro", "Nuovo nome"]


def test_errors_are_reported_per_row_and_block_confirm_unless_skipped(adm):
    f = "codice,nome,descrizione\n,Buono,x\nHW-999,Fantasma,y\n,,solo descr\n"
    r = preview(adm, "entity:hardware", csv_file(f))
    errs = [x for x in r.data["results"] if x["action"] == "error"]
    assert {e["row"] for e in errs} == {3, 4}
    assert {e["error"]["code"] for e in errs} == {"import_code_not_found", "import_name_required"}
    assert confirm(adm, r.data["id"]).data["code"] == "import_has_errors"
    ok = confirm(adm, r.data["id"], skip_errors=True)
    assert (
        ok.status_code == 200
        and ok.data["summary"]["created"] == 1
        and adm.get(HW).data["count"] == 1
    )
    rep = adm.get(f"{IE}jobs/{r.data['id']}/report/")
    assert b"import_code_not_found" in rep.content


def test_header_validation(adm):
    assert (
        preview(adm, "entity:hardware", csv_file("nome,colonna_strana\nx,y\n")).data["code"]
        == "import_unknown_columns"
    )
    assert (
        preview(adm, "entity:hardware", csv_file("descrizione\nx\n")).data["code"]
        == "import_missing_columns"
    )
    assert preview(adm, "entity:nope", csv_file("nome\nx\n")).status_code == 404
    assert (
        preview(adm, "entity:hardware", SimpleUploadedFile("x.csv", b"\xff\xfe\x00bad")).data[
            "code"
        ]
        == "import_bad_encoding"
    )


def test_roundtrip_with_custom_fields_links_users_and_model_fields(adm, admin_user):
    CustomFieldDefinition.objects.create(
        entity_type="hardware", name="sn", type="text", labels={"it": "Seriale"}
    )
    CustomFieldDefinition.objects.create(
        entity_type="hardware",
        name="crit",
        type="select",
        labels={"it": "Crit"},
        options=[{"value": "alta", "labels": {"it": "Alta"}}],
    )
    CustomFieldDefinition.objects.create(
        entity_type="hardware", name="garanzia", type="date", labels={"it": "G"}
    )
    site = adm.post("/api/inventory/sites/", {"name": "Sede 1"}, format="json").data
    u = make_user("resp@example.com")
    f = (
        "nome,responsabili,cf:sn,cf:crit,cf:garanzia,link:hardware-site\n"
        f"Srv,resp@example.com,SN1,alta,31/12/2027,{site['code']}\n"
        "Altro,,,,,\n"
    )
    r = preview(adm, "entity:hardware", csv_file(f))
    assert r.data["summary"]["created"] == 2, r.data["results"]
    confirm(adm, r.data["id"])
    srv = next(x for x in adm.get(HW).data["results"] if x["name"] == "Srv")
    assert srv["custom_fields"]["sn"] == "SN1" and srv["custom_fields"]["garanzia"] == "2027-12-31"
    assert srv["connections"]["hardware-site"] == [site["id"]]
    assert srv["responsible_users"][0]["id"] == str(u.pk)
    # xlsx: esporta → reimporta = tutto invariato
    exp = adm.get(f"{IE}entity:hardware/export/")
    ws = load_workbook(io.BytesIO(exp.content)).active
    assert ws.cell(1, 1).value == "codice" and ws.max_row == 3
    r2 = preview(adm, "entity:hardware", SimpleUploadedFile("e.xlsx", exp.content))
    assert r2.data["summary"] == {
        "created": 0,
        "updated": 0,
        "unchanged": 2,
        "skipped": 0,
        "error": 0,
        "total": 2,
    }


def test_absent_column_leaves_data_present_empty_clears(adm):
    CustomFieldDefinition.objects.create(
        entity_type="hardware", name="sn", type="text", labels={"it": "S"}
    )
    adm.post(HW, {"name": "A", "custom_fields": {"sn": "X1"}}, format="json")
    r = preview(adm, "entity:hardware", csv_file("codice,nome\nHW-001,A2\n"))
    confirm(adm, r.data["id"])
    assert (
        adm.get(HW).data["results"][0]["custom_fields"]["sn"] == "X1"
    )  # colonna assente: invariato
    r = preview(adm, "entity:hardware", csv_file("codice,cf:sn\nHW-001,\n"))
    confirm(adm, r.data["id"])
    assert (
        adm.get(HW).data["results"][0]["custom_fields"]["sn"] is None
    )  # presente e vuota: svuotato


def test_invalid_cells_give_row_errors(adm):
    f = "nome,cf:inesistente\nA,1\n"
    assert preview(adm, "entity:hardware", csv_file(f)).data["code"] == "import_unknown_columns"
    r = preview(adm, "entity:person", csv_file("nome,campo:user\nP,nessuno@example.com\n"))
    assert r.data["results"][0]["error"]["reason"] == "unknown_user"
    r = preview(adm, "entity:hardware", csv_file("nome,link:hardware-site\nA,SIT-099\n"))
    assert r.data["results"][0]["error"]["reason"] == "unknown_link"


def test_links_to_items_created_earlier_in_the_same_file(adm):
    f = "nome\nSede X\n"
    confirm(adm, preview(adm, "entity:site", csv_file(f)).data["id"])
    f = "nome,link:hardware-site\nH1,SIT-001\nH2,SIT-001\n"
    r = preview(adm, "entity:hardware", csv_file(f))
    assert r.data["summary"]["created"] == 2


def test_template_download_has_only_headers(adm):
    r = adm.get(f"{IE}entity:hardware/export/", {"template": "1", "fmt": "csv"})
    lines = r.content.decode("utf-8-sig").strip().splitlines()
    assert len(lines) == 1 and lines[0].startswith("codice,nome,descrizione,responsabili")


def test_catalog_roundtrip_and_update_from_file(adm):
    exp = adm.get(f"{IE}catalog:impact_scale/export/", {"fmt": "csv"})
    text = exp.content.decode("utf-8-sig")
    assert (
        text.splitlines()[0].startswith("codice,etichetta_it,etichetta_en") and "MEDIO_ALTO" in text
    )
    r = preview(adm, "catalog:impact_scale", csv_file(text))
    assert r.data["summary"]["unchanged"] == 5 and r.data["summary"]["error"] == 0
    f = "codice,etichetta_it,dato:value\nBASSO,Minimo,2\nNUOVO,Nuovo,12\n"
    r = preview(adm, "catalog:impact_scale", csv_file(f))
    assert (r.data["summary"]["updated"], r.data["summary"]["created"]) == (1, 1)
    confirm(adm, r.data["id"])
    assert queries.get("impact_scale", "BASSO").labels["it"] == "Minimo"
    assert queries.get("impact_scale", "NUOVO").data["value"] == 12
    bad = preview(adm, "catalog:impact_scale", csv_file("codice,etichetta_it,dato:value\nX,x,6\n"))
    assert bad.data["results"][0]["error"]["code"] == "catalog_duplicate_value"


def test_import_requires_the_import_permission_not_just_edit(adm):
    u = make_user("ct@example.com", "contributor")
    c = APIClient()
    c.force_authenticate(u)
    assert preview(c, "entity:hardware", csv_file("nome\nX\n")).status_code == 403
    adm.put(
        "/api/roles/contributor/permissions/",
        {"permissions": {"hardware": ["view", "import"]}},
        format="json",
    )
    c2 = APIClient()
    c2.force_authenticate(
        type(u).objects.get(pk=u.pk)
    )  # istanza nuova: i permessi si leggono per richiesta
    r = preview(c2, "entity:hardware", csv_file("nome\nX\n"))
    assert r.status_code == 201 and confirm(c2, r.data["id"]).status_code == 200
